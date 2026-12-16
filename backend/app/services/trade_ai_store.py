"""SQLAlchemy persistence stores for Trade AI ResearchJobRunner and OutreachDraftService."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.models import OutreachDraft, ResearchJob
from app.services.email_suppressions import is_email_suppressed, normalize_email, record_email_suppression
from app.trade_ai.outreach import OutreachDraftStore
from app.trade_ai.research_runner import ResearchJobStore
from app.trade_ai.schemas import (
    OutreachDraftRecord,
    OutreachDraftStatus,
    ResearchFinding,
    ResearchJobRecord,
    ResearchJobStatus,
    ResearchJobType,
)

_DB_JOB_TYPE_MAP: dict[ResearchJobType, str] = {
    ResearchJobType.AGGREGATE_TRADE_FLOW: "trade_flow_sync",
    ResearchJobType.HS_CORRIDOR_ANALYSIS: "trade_flow_sync",
    ResearchJobType.RFQ_SUPPLIER_DISCOVERY: "rfq_matching",
}

_DB_DRAFT_STATUS_MAP: dict[OutreachDraftStatus, str] = {
    OutreachDraftStatus.DRAFT: "draft",
    OutreachDraftStatus.PENDING_APPROVAL: "draft",
    OutreachDraftStatus.APPROVED: "approved",
    OutreachDraftStatus.REJECTED: "rejected",
    OutreachDraftStatus.SENT: "sent",
    OutreachDraftStatus.CANCELLED: "rejected",
}


def _safe_uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _apply_rls_if_postgres(
    db: Session,
    *,
    user_id: uuid.UUID | None = None,
    org_id: uuid.UUID | None = None,
    role: str = "admin",
    bypass: bool = False,
) -> None:
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        set_rls_context(db, user_id=user_id, org_id=org_id, role=role, bypass=bypass)


def _row_to_job_record(row: ResearchJob) -> ResearchJobRecord:
    qparams = dict(row.query_params or {})
    summary = dict(row.result_summary or {})
    raw_type = qparams.get("trade_ai_job_type") or ResearchJobType.HS_CORRIDOR_ANALYSIS.value
    try:
        job_type = ResearchJobType(raw_type)
    except ValueError:
        job_type = ResearchJobType.HS_CORRIDOR_ANALYSIS
    try:
        status_val = ResearchJobStatus(row.status)
    except ValueError:
        status_val = ResearchJobStatus.QUEUED

    findings = [
        ResearchFinding.model_validate(item)
        for item in (summary.get("findings") or [])
        if isinstance(item, dict)
    ]
    return ResearchJobRecord(
        job_id=str(row.id),
        org_id=str(row.organization_id),
        created_by_user_id=str(row.requested_by_user_id),
        job_type=job_type,
        title=str(qparams.get("title") or "Trade Intelligence Job"),
        params=dict(qparams.get("params") or {}),
        status=status_val,
        findings=findings,
        ai_summary=summary.get("ai_summary"),
        ai_provider_used=row.provider_used,
        error_message=row.error_message,
        created_at=row.created_at,
        started_at=row.started_at,
        completed_at=row.completed_at,
    )


class SQLAlchemyResearchJobStore(ResearchJobStore):
    """PostgreSQL-backed store for Trade AI research jobs (with optional SQLite session injection)."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] = SessionLocal,
        admin_session_factory: Callable[[], Session] = get_admin_session,
    ) -> None:
        self._session_factory = session_factory
        self._admin_session_factory = admin_session_factory

    def save(self, job: ResearchJobRecord) -> ResearchJobRecord:
        job_uuid = uuid.UUID(job.job_id)
        org_uuid = uuid.UUID(job.org_id)
        user_uuid = uuid.UUID(job.created_by_user_id)
        db: Session = self._session_factory()
        try:
            _apply_rls_if_postgres(db, user_id=user_uuid, org_id=org_uuid, role="admin", bypass=False)
            row = db.get(ResearchJob, job_uuid)
            if row is None:
                row = ResearchJob(
                    id=job_uuid,
                    organization_id=org_uuid,
                    requested_by_user_id=user_uuid,
                    job_type=_DB_JOB_TYPE_MAP.get(job.job_type, "trade_flow_sync"),
                    mode="trade_ai",
                    created_at=job.created_at,
                )
                db.add(row)
            row.job_type = _DB_JOB_TYPE_MAP.get(job.job_type, "trade_flow_sync")
            row.mode = "trade_ai"
            row.status = job.status.value
            row.provider_used = job.ai_provider_used or "deterministic"
            row.query_params = {
                "trade_ai_job_type": job.job_type.value,
                "title": job.title,
                "params": job.params,
            }
            row.result_summary = {
                "findings": [f.model_dump(mode="json") for f in job.findings],
                "ai_summary": job.ai_summary,
            }
            row.error_message = job.error_message
            row.started_at = job.started_at
            row.completed_at = job.completed_at
            db.commit()
            db.refresh(row)
            return _row_to_job_record(row)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, job_id: str) -> ResearchJobRecord | None:
        job_uuid = _safe_uuid(job_id)
        if job_uuid is None:
            return None
        db = self._admin_session_factory()
        try:
            row = db.get(ResearchJob, job_uuid)
            if row is None or row.mode != "trade_ai":
                return None
            return _row_to_job_record(row)
        finally:
            db.close()

    def list_for_org(self, org_id: str, limit: int = 50) -> list[ResearchJobRecord]:
        org_uuid = _safe_uuid(org_id)
        if org_uuid is None:
            return []
        db = self._session_factory()
        try:
            _apply_rls_if_postgres(db, org_id=org_uuid, role="admin", bypass=False)
            rows = (
                db.query(ResearchJob)
                .filter(
                    ResearchJob.organization_id == org_uuid,
                    ResearchJob.mode == "trade_ai",
                )
                .order_by(desc(ResearchJob.created_at))
                .limit(limit)
                .all()
            )
            return [_row_to_job_record(r) for r in rows]
        finally:
            db.close()

    def count_active_for_org(self, org_id: str) -> int:
        org_uuid = _safe_uuid(org_id)
        if org_uuid is None:
            return 0
        db = self._session_factory()
        try:
            _apply_rls_if_postgres(db, org_id=org_uuid, role="admin", bypass=False)
            return (
                db.query(ResearchJob)
                .filter(
                    ResearchJob.organization_id == org_uuid,
                    ResearchJob.mode == "trade_ai",
                    ResearchJob.status.in_(["queued", "running"]),
                )
                .count()
            )
        finally:
            db.close()


def _row_to_draft_record(row: OutreachDraft) -> OutreachDraftRecord:
    meta: dict[str, Any] = dict(row.metadata_json or {})
    if meta:
        return OutreachDraftRecord.model_validate(meta)
    return OutreachDraftRecord(
        draft_id=str(row.id),
        org_id=str(row.organization_id),
        created_by_user_id=str(row.created_by_user_id),
        recipient_org_id=None,
        recipient_company=row.recipient_name,
        recipient_contact=row.recipient_email or "",
        consent_basis="Verified marketplace record",
        opt_in_verified=True,
        product_name="Agricultural Commodity",
        hs_code="100630",
        rfq_id=str(row.rfq_id) if row.rfq_id else None,
        subject=row.subject,
        body=row.body,
        status=OutreachDraftStatus(row.status),
        ai_provider_used=row.provider_used,
        approved_by_user_id=str(row.approved_by_user_id) if row.approved_by_user_id else None,
        approved_at=row.approved_at,
        sent_at=row.sent_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SQLAlchemyOutreachDraftStore(OutreachDraftStore):
    """PostgreSQL-backed store for Trade AI single-recipient outreach drafts and opt-outs."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] = SessionLocal,
        admin_session_factory: Callable[[], Session] = get_admin_session,
    ) -> None:
        self._session_factory = session_factory
        self._admin_session_factory = admin_session_factory

    def save(self, draft: OutreachDraftRecord) -> OutreachDraftRecord:
        draft_uuid = uuid.UUID(draft.draft_id)
        org_uuid = uuid.UUID(draft.org_id)
        user_uuid = uuid.UUID(draft.created_by_user_id)
        db = self._session_factory()
        try:
            _apply_rls_if_postgres(db, user_id=user_uuid, org_id=org_uuid, role="admin", bypass=False)
            row = db.get(OutreachDraft, draft_uuid)
            if row is None:
                row = OutreachDraft(
                    id=draft_uuid,
                    organization_id=org_uuid,
                    created_by_user_id=user_uuid,
                    rfq_id=_safe_uuid(draft.rfq_id),
                    created_at=draft.created_at,
                )
                db.add(row)
            row.recipient_name = draft.recipient_company[:180]
            row.recipient_email = draft.recipient_contact[:255] if draft.recipient_contact else None
            row.subject = draft.subject[:255]
            row.body = draft.body
            row.status = _DB_DRAFT_STATUS_MAP.get(draft.status, "draft")
            row.approved_by_user_id = _safe_uuid(draft.approved_by_user_id)
            row.approved_at = draft.approved_at
            row.sent_at = draft.sent_at
            row.provider_used = draft.ai_provider_used[:60]
            row.metadata_json = draft.model_dump(mode="json")
            row.updated_at = draft.updated_at
            db.commit()
            db.refresh(row)
            return _row_to_draft_record(row)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, draft_id: str) -> OutreachDraftRecord | None:
        draft_uuid = _safe_uuid(draft_id)
        if draft_uuid is None:
            return None
        db = self._admin_session_factory()
        try:
            row = db.get(OutreachDraft, draft_uuid)
            if row is None:
                return None
            return _row_to_draft_record(row)
        finally:
            db.close()

    def list_for_org(self, org_id: str) -> list[OutreachDraftRecord]:
        org_uuid = _safe_uuid(org_id)
        if org_uuid is None:
            return []
        db = self._session_factory()
        try:
            _apply_rls_if_postgres(db, org_id=org_uuid, role="admin", bypass=False)
            rows = (
                db.query(OutreachDraft)
                .filter(OutreachDraft.organization_id == org_uuid)
                .order_by(desc(OutreachDraft.created_at))
                .all()
            )
            return [_row_to_draft_record(r) for r in rows]
        finally:
            db.close()

    def add_opt_out(self, contact_value: str) -> None:
        normalized = normalize_email(contact_value)
        if not normalized:
            return
        db = self._admin_session_factory()
        try:
            if not is_email_suppressed(db, normalized):
                record_email_suppression(
                    db,
                    email=normalized,
                    reason="trade_ai_opt_out",
                    provider="trade_ai_outreach",
                )
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def is_opted_out(self, contact_value: str) -> bool:
        normalized = normalize_email(contact_value)
        if not normalized:
            return False
        db = self._admin_session_factory()
        try:
            return is_email_suppressed(db, normalized)
        finally:
            db.close()
