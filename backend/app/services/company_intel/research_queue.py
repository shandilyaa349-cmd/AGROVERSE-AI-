"""Durable PostgreSQL-backed company research job queue (JOB-01 / JOB-02).

Replaces the previous process-local dict + daemon-thread queue so jobs survive
restarts, can be claimed safely across multiple workers (`FOR UPDATE SKIP LOCKED`
on PostgreSQL), support lease recovery, retry with exponential backoff + jitter,
idempotency keys, and cooperative cancellation.

Reuses `run_autonomous_pipeline` from `agents.py` as the single shared orchestrator.
"""

from __future__ import annotations

import random
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, set_rls_context
from app.models.company_intel import IntelResearchJob

from .agents import run_autonomous_pipeline
from .registry import get_intel_provider_registry

DEFAULT_LEASE_SECONDS = 120
DEFAULT_MAX_ATTEMPTS = 3


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _backoff_seconds(attempts: int) -> float:
    base = min(60.0, 2.0 ** max(0, attempts - 1))
    jitter = random.uniform(0.0, min(2.0, base * 0.25))
    return base + jitter


def _row_to_job(row: IntelResearchJob) -> ResearchJob:
    result = row.result_json if isinstance(row.result_json, dict) else {}
    return ResearchJob(
        job_id=str(row.id),
        org_id=str(row.org_id),
        user_id=str(row.user_id),
        query=row.query,
        country=row.country,
        commodities=[row.product] if row.product else list(result.get("requested_commodities") or []),
        status=row.status,
        created_at=row.created_at.isoformat() if row.created_at else _utcnow().isoformat(),
        updated_at=row.updated_at.isoformat() if row.updated_at else _utcnow().isoformat(),
        completed_at=row.completed_at.isoformat() if row.completed_at else None,
        attempts=int(row.attempts or 0),
        max_attempts=int(row.max_attempts or DEFAULT_MAX_ATTEMPTS),
        worker_id=row.worker_id,
        idempotency_key=row.idempotency_key,
        cancel_requested=bool(row.cancel_requested),
        error_code=row.error_code,
        candidates=list(result.get("candidates") or []),
        lead_scores=list(result.get("lead_scores") or []),
        provider_results=list(result.get("provider_results") or []),
        agent_trace=list(result.get("agent_trace") or []),
        ai_summary=dict(row.ai_summary_json or {}) if isinstance(row.ai_summary_json, dict) else {},
        error=row.error,
    )


@dataclass
class ResearchJob:
    job_id: str
    org_id: str
    user_id: str
    query: str
    country: str | None
    commodities: list[str]
    status: str = "queued"  # queued | running | completed | partial | failed | cancelled
    created_at: str = field(default_factory=lambda: _utcnow().isoformat())
    updated_at: str = field(default_factory=lambda: _utcnow().isoformat())
    completed_at: str | None = None
    attempts: int = 0
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    worker_id: str | None = None
    idempotency_key: str | None = None
    cancel_requested: bool = False
    error_code: str | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    lead_scores: list[dict[str, Any]] = field(default_factory=list)
    provider_results: list[dict[str, Any]] = field(default_factory=list)
    agent_trace: list[dict[str, Any]] = field(default_factory=list)
    ai_summary: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DurableResearchJobQueue:
    """PostgreSQL-backed tenant-scoped research job queue with lease recovery and retries."""

    def __init__(self, *, lease_seconds: int = DEFAULT_LEASE_SECONDS) -> None:
        self._lease_seconds = lease_seconds

    def _open_session(self, *, org_id: str | None = None, bypass: bool = False) -> Session:
        db = SessionLocal()
        if org_id:
            set_rls_context(db, user_id="", org_id=org_id, role="member", bypass=bypass)
        elif bypass:
            set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        return db

    def enqueue(
        self,
        *,
        org_id: str,
        user_id: str,
        query: str,
        country: str | None = None,
        commodities: list[str] | None = None,
        provider_ids: list[str] | None = None,
        use_ollama_summary: bool = True,
        idempotency_key: str | None = None,
        run_sync: bool = False,
        db: Session | None = None,
    ) -> ResearchJob:
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id=user_id, org_id=org_id, role="member", bypass=False)

            idem = idempotency_key.strip()[:120] if idempotency_key and idempotency_key.strip() else None
            if idem:
                existing = (
                    session.query(IntelResearchJob)
                    .filter(
                        IntelResearchJob.org_id == str(org_id),
                        IntelResearchJob.idempotency_key == idem,
                    )
                    .order_by(IntelResearchJob.created_at.desc())
                    .first()
                )
                if existing is not None:
                    return _row_to_job(existing)

            comm_list = [c.strip() for c in (commodities or []) if c and c.strip()]
            now = _utcnow()
            row = IntelResearchJob(
                org_id=str(org_id),
                user_id=str(user_id),
                query=query.strip()[:240],
                country=country.strip().upper()[:4] if country else None,
                product=comm_list[0][:120] if comm_list else None,
                status="queued",
                candidate_count=0,
                result_json={"requested_commodities": comm_list},
                ai_summary_json={},
                idempotency_key=idem,
                attempts=0,
                max_attempts=DEFAULT_MAX_ATTEMPTS,
                next_run_at=now,
                cancel_requested=False,
                provider_ids_json=list(provider_ids or []),
                use_ollama_summary=bool(use_ollama_summary),
            )
            try:
                session.add(row)
                session.commit()
                session.refresh(row)
                job_id = str(row.id)
            except IntegrityError:
                session.rollback()
                if idem:
                    existing = (
                        session.query(IntelResearchJob)
                        .filter(
                            IntelResearchJob.org_id == str(org_id),
                            IntelResearchJob.idempotency_key == idem,
                        )
                        .order_by(IntelResearchJob.created_at.desc())
                        .first()
                    )
                    if existing is not None:
                        return _row_to_job(existing)
                raise
        finally:
            if own_db:
                session.close()

        if run_sync:
            self.execute_job_by_id(job_id, org_id=str(org_id), worker_id="sync-inline", db=db)
        else:
            # Fire a single best-effort local pickup thread; durable row remains in DB
            # so any dedicated worker or restart recovery can claim it if this exits.
            t = threading.Thread(
                target=self._safe_background_execute,
                kwargs={"job_id": job_id, "org_id": str(org_id)},
                daemon=True,
                name=f"intel-job-{job_id[:8]}",
            )
            t.start()

        loaded = self.get_for_org(job_id, str(org_id), db=db)
        return loaded if loaded is not None else _row_to_job(row)

    def _safe_background_execute(self, *, job_id: str, org_id: str) -> None:
        try:
            self.execute_job_by_id(job_id, org_id=org_id, worker_id=f"thread-{threading.get_ident()}")
        except Exception:
            # Failure state is persisted on the row by execute_job_by_id.
            pass

    def get_for_org(self, job_id: str, org_id: str, *, db: Session | None = None) -> ResearchJob | None:
        try:
            jid = uuid.UUID(str(job_id))
        except ValueError:
            return None
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id="", org_id=org_id, role="member", bypass=False)
            row = (
                session.query(IntelResearchJob)
                .filter(IntelResearchJob.id == jid, IntelResearchJob.org_id == str(org_id))
                .first()
            )
            return _row_to_job(row) if row is not None else None
        finally:
            if own_db:
                session.close()

    def list_for_org(self, org_id: str, limit: int = 25, *, db: Session | None = None) -> list[ResearchJob]:
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id="", org_id=org_id, role="member", bypass=False)
            rows = (
                session.query(IntelResearchJob)
                .filter(IntelResearchJob.org_id == str(org_id))
                .order_by(IntelResearchJob.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [_row_to_job(r) for r in rows]
        finally:
            if own_db:
                session.close()

    def cancel_for_org(self, job_id: str, org_id: str, *, db: Session | None = None) -> ResearchJob | None:
        try:
            jid = uuid.UUID(str(job_id))
        except ValueError:
            return None
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id="", org_id=org_id, role="member", bypass=False)
            q = session.query(IntelResearchJob).filter(
                IntelResearchJob.id == jid,
                IntelResearchJob.org_id == str(org_id),
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                q = q.with_for_update()
            row = q.first()
            if row is None:
                return None
            if row.status in {"completed", "failed", "cancelled"}:
                return _row_to_job(row)
            row.cancel_requested = True
            if row.status == "queued":
                row.status = "cancelled"
                row.completed_at = _utcnow()
                row.lease_expires_at = None
                row.worker_id = None
            row.updated_at = _utcnow()
            session.commit()
            session.refresh(row)
            return _row_to_job(row)
        finally:
            if own_db:
                session.close()

    def retry_for_org(self, job_id: str, org_id: str, *, db: Session | None = None) -> ResearchJob | None:
        try:
            jid = uuid.UUID(str(job_id))
        except ValueError:
            return None
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id="", org_id=org_id, role="member", bypass=False)
            q = session.query(IntelResearchJob).filter(
                IntelResearchJob.id == jid,
                IntelResearchJob.org_id == str(org_id),
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                q = q.with_for_update()
            row = q.first()
            if row is None:
                return None
            if row.status not in {"failed", "cancelled", "partial"}:
                return _row_to_job(row)
            row.status = "queued"
            row.cancel_requested = False
            row.error = None
            row.error_code = None
            row.worker_id = None
            row.lease_expires_at = None
            row.completed_at = None
            row.next_run_at = _utcnow()
            row.updated_at = _utcnow()
            session.commit()
            session.refresh(row)
            return _row_to_job(row)
        finally:
            if own_db:
                session.close()

    def claim_next_job(self, *, worker_id: str, db: Session) -> IntelResearchJob | None:
        """Atomically claim one queued or expired-lease job using SKIP LOCKED on PostgreSQL."""
        now = _utcnow()
        q = (
            db.query(IntelResearchJob)
            .filter(
                or_(
                    and_(
                        IntelResearchJob.status == "queued",
                        or_(IntelResearchJob.next_run_at.is_(None), IntelResearchJob.next_run_at <= now),
                    ),
                    and_(
                        IntelResearchJob.status == "running",
                        IntelResearchJob.lease_expires_at.isnot(None),
                        IntelResearchJob.lease_expires_at < now,
                    ),
                )
            )
            .order_by(IntelResearchJob.created_at.asc())
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        row = q.first()
        if row is None:
            return None
        if row.cancel_requested:
            row.status = "cancelled"
            row.completed_at = now
            row.worker_id = None
            row.lease_expires_at = None
            db.commit()
            return None
        row.status = "running"
        row.attempts = int(row.attempts or 0) + 1
        row.worker_id = worker_id[:120]
        row.heartbeat_at = now
        row.lease_expires_at = now + timedelta(seconds=self._lease_seconds)
        row.updated_at = now
        db.commit()
        db.refresh(row)
        return row

    def reclaim_expired_leases(self, db: Session) -> int:
        """Recover running jobs whose worker lease has expired."""
        now = _utcnow()
        expired = (
            db.query(IntelResearchJob)
            .filter(
                IntelResearchJob.status == "running",
                IntelResearchJob.lease_expires_at.isnot(None),
                IntelResearchJob.lease_expires_at < now,
            )
            .all()
        )
        reclaimed = 0
        for row in expired:
            if row.cancel_requested:
                row.status = "cancelled"
                row.completed_at = now
            elif int(row.attempts or 0) >= int(row.max_attempts or DEFAULT_MAX_ATTEMPTS):
                row.status = "failed"
                row.error_code = "lease_expired_max_attempts"
                row.error = "Worker lease expired after maximum attempts."
                row.completed_at = now
            else:
                row.status = "queued"
                row.next_run_at = now + timedelta(seconds=_backoff_seconds(int(row.attempts or 1)))
            row.worker_id = None
            row.lease_expires_at = None
            row.updated_at = now
            reclaimed += 1
        if reclaimed:
            db.commit()
        return reclaimed

    def execute_job_by_id(
        self,
        job_id: str,
        *,
        org_id: str,
        worker_id: str = "worker",
        db: Session | None = None,
    ) -> ResearchJob | None:
        try:
            jid = uuid.UUID(str(job_id))
        except ValueError:
            return None
        own_db = db is None
        session = db or self._open_session(org_id=org_id, bypass=False)
        try:
            if not own_db:
                set_rls_context(session, user_id="", org_id=org_id, role="member", bypass=False)
            now = _utcnow()
            q = session.query(IntelResearchJob).filter(
                IntelResearchJob.id == jid,
                IntelResearchJob.org_id == str(org_id),
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                q = q.with_for_update()
            row = q.first()
            if row is None:
                return None
            if row.cancel_requested:
                row.status = "cancelled"
                row.completed_at = now
                row.worker_id = None
                row.lease_expires_at = None
                session.commit()
                session.refresh(row)
                return _row_to_job(row)
            if row.status == "running" and row.lease_expires_at is not None:
                exp = row.lease_expires_at if row.lease_expires_at.tzinfo else row.lease_expires_at.replace(tzinfo=UTC)
                if exp > now and row.worker_id != worker_id:
                    return _row_to_job(row)

            row.status = "running"
            row.attempts = int(row.attempts or 0) + 1
            row.worker_id = worker_id[:120]
            row.heartbeat_at = now
            row.lease_expires_at = now + timedelta(seconds=self._lease_seconds)
            row.updated_at = now
            session.commit()

            query = row.query
            country = row.country
            product = row.product
            provider_ids = list(row.provider_ids_json or []) or None
            use_ollama = bool(row.use_ollama_summary)

            pipeline_out = run_autonomous_pipeline(
                query=query,
                country=country,
                product=product,
                limit=10,
                use_ollama=use_ollama,
                provider_ids=provider_ids,
                db=session,
                org_id=str(org_id),
                registry=get_intel_provider_registry(),
            )

            # Re-check cancellation before committing side effects
            session.refresh(row)
            if row.cancel_requested:
                row.status = "cancelled"
                row.completed_at = _utcnow()
                row.worker_id = None
                row.lease_expires_at = None
                row.updated_at = _utcnow()
                session.commit()
                session.refresh(row)
                return _row_to_job(row)

            records = pipeline_out.get("records") or []
            provider_results = pipeline_out.get("provider_results") or []
            candidates = [r["company"] for r in records if isinstance(r, dict) and "company" in r]
            lead_scores = [r["lead_score"] for r in records if isinstance(r, dict) and "lead_score" in r]

            any_provider_ok = any(
                p.get("status") in {"verified", "estimated", "unverified", "ok"}
                for p in provider_results
            )
            if not provider_results:
                final_status = "failed"
                error_code = "no_providers"
                error_msg = "No providers executed for this research job."
            elif not any_provider_ok and not candidates:
                final_status = "failed"
                error_code = "all_providers_unavailable"
                error_msg = "All configured providers were unavailable."
            elif not any_provider_ok:
                final_status = "partial"
                error_code = "provider_partial_failure"
                error_msg = None
            else:
                final_status = "completed"
                error_code = None
                error_msg = None

            row.status = final_status
            row.candidate_count = len(candidates)
            row.result_json = {
                "requested_commodities": pipeline_out.get("requested_commodities") or [],
                "candidates": candidates,
                "lead_scores": lead_scores,
                "provider_results": [
                    {
                        "provider_id": p.get("provider_id"),
                        "status": p.get("status"),
                        "count": p.get("candidate_count", 0),
                        "message": p.get("message", ""),
                        "from_cache": p.get("from_cache", False),
                    }
                    for p in provider_results
                ],
                "agent_trace": pipeline_out.get("agent_trace") or [],
            }
            row.ai_summary_json = pipeline_out.get("ai_summary") or {}
            row.error = error_msg
            row.error_code = error_code
            row.worker_id = None
            row.lease_expires_at = None
            row.completed_at = _utcnow()
            row.updated_at = _utcnow()
            session.commit()
            session.refresh(row)
            return _row_to_job(row)
        except Exception as exc:
            session.rollback()
            try:
                err_row = (
                    session.query(IntelResearchJob)
                    .filter(IntelResearchJob.id == jid, IntelResearchJob.org_id == str(org_id))
                    .first()
                )
                if err_row is not None:
                    if int(err_row.attempts or 0) < int(err_row.max_attempts or DEFAULT_MAX_ATTEMPTS):
                        err_row.status = "queued"
                        err_row.next_run_at = _utcnow() + timedelta(seconds=_backoff_seconds(int(err_row.attempts or 1)))
                        err_row.error_code = f"retryable:{type(exc).__name__}"[:64]
                    else:
                        err_row.status = "failed"
                        err_row.error_code = type(exc).__name__[:64]
                        err_row.completed_at = _utcnow()
                    err_row.error = f"{type(exc).__name__}: {exc}"[:1000]
                    err_row.worker_id = None
                    err_row.lease_expires_at = None
                    err_row.updated_at = _utcnow()
                    session.commit()
                    session.refresh(err_row)
                    return _row_to_job(err_row)
            except Exception:
                session.rollback()
            raise
        finally:
            if own_db:
                session.close()


# Keep alias for backwards compatibility with any direct imports.
ResearchJobQueue = DurableResearchJobQueue

_default_queue = DurableResearchJobQueue()


def get_research_queue() -> DurableResearchJobQueue:
    return _default_queue
