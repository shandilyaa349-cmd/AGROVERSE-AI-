"""Claim committed ASK jobs and execute them outside the originating HTTP request."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.core.state_machine import apply_state_transition
from app.models import DatasetDefinition, MonitorRule, ResearchJob
from app.models.organization import Membership

logger = logging.getLogger("agroverse.ask_dispatch")
MAX_ATTEMPTS = 3
LEASE_DURATION = timedelta(minutes=8)


def _lease_duration_for_job(job: ResearchJob) -> timedelta:
    """Keep long, explicitly authorized public research from being reclaimed mid-run."""
    extra = (getattr(job, "query_params", None) or {}).get("extra_params") or {}
    if extra.get("public_leads_only") is True and extra.get("web_consent") is True and job.depth == "deep":
        return timedelta(minutes=18)  # 15-minute research cap plus shutdown margin
    return LEASE_DURATION


def _now() -> datetime:
    return datetime.now(timezone.utc)


def claim_next_job(job_id: uuid.UUID | None = None) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, str, uuid.UUID] | None:
    """Atomically claim one due job; an expired claim is eligible for recovery."""
    with get_admin_session() as db:
        now = _now()
        query = (
            db.query(ResearchJob)
            .filter(
                or_(ResearchJob.job_type.like("ask_%"), ResearchJob.job_type == "bi_summary"),
                ResearchJob.query_params["dispatch_mode"].as_string() == "worker_cron",
                or_(
                    (ResearchJob.status == "queued") &
                    (ResearchJob.next_attempt_at.is_(None) | (ResearchJob.next_attempt_at <= now)),
                    (ResearchJob.status == "running") & (ResearchJob.lease_expires_at < now),
                ),
            )
        )
        if job_id is not None:
            query = query.filter(ResearchJob.id == job_id)
        jobs = (
            query.order_by(ResearchJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(10)
            .all()
        )
        for job in jobs:
            params = getattr(job, "query_params", None) or {}
            if (getattr(job, "idempotency_key", None) or "").startswith("workspace:"):
                from app.services.ai_workspace import authorize_job
                if not authorize_job(db, job):
                    job.cancel_requested = True
            if getattr(job, "idempotency_key", None) and job.idempotency_key.startswith("monitor:") and params.get("monitor_rule_id"):
                rule = db.query(MonitorRule).filter_by(id=uuid.UUID(params["monitor_rule_id"]),
                    organization_id=job.organization_id, user_id=job.requested_by_user_id).first()
                if not rule or rule.status != "active":
                    job.cancel_requested = True
            if job.cancel_requested or job.execution_attempts >= MAX_ATTEMPTS:
                apply_state_transition(
                    db,
                    job,
                    "status",
                    "cancelled" if job.cancel_requested else "failed",
                    workflow="ask_job",
                    actor_role="worker",
                    resource_type="research_job",
                    resource_id=job.id,
                    actor_user_id=job.requested_by_user_id,
                    actor_org_id=job.organization_id,
                    metadata={"trigger": "claim_recovery", "attempts": job.execution_attempts},
                )
                job.error_message = None if job.cancel_requested else "Research stopped after repeated interrupted attempts."
                job.completed_at = now
                from app.services.monitor_scheduler import finish_research_monitor
                finish_research_monitor(db, job)
                continue
            membership = db.query(Membership).filter(
                Membership.user_id == job.requested_by_user_id,
                Membership.organization_id == job.organization_id,
            ).first()
            if membership is None:
                apply_state_transition(
                    db,
                    job,
                    "status",
                    "failed",
                    workflow="ask_job",
                    actor_role="worker",
                    resource_type="research_job",
                    resource_id=job.id,
                    actor_user_id=job.requested_by_user_id,
                    actor_org_id=job.organization_id,
                    metadata={"trigger": "claim_membership_check"},
                )
                job.error_message = "Requesting user no longer belongs to this organization."
                job.completed_at = now
                continue
            token = uuid.uuid4()
            apply_state_transition(
                db,
                job,
                "status",
                "running",
                workflow="ask_job",
                actor_role="worker",
                resource_type="research_job",
                resource_id=job.id,
                actor_user_id=job.requested_by_user_id,
                actor_org_id=job.organization_id,
                metadata={"trigger": "claim"},
            )
            job.started_at = now
            job.lease_token = token
            job.lease_expires_at = now + _lease_duration_for_job(job)
            job.execution_attempts += 1
            db.commit()
            return job.id, job.organization_id, job.requested_by_user_id, membership.role, token
        db.commit()
    return None


def run_next_job(job_id: uuid.UUID | None = None) -> bool:
    """Run at most one claimed job; cron repeats and recovers interrupted claims."""
    claim = claim_next_job() if job_id is None else claim_next_job(job_id)
    if claim is None:
        return False
    job_id, org_id, user_id, role, token = claim
    started = time.perf_counter()
    queue_ms = 0.0
    outcome = "dispatched"
    try:
        with SessionLocal() as db:
            set_rls_context(db, user_id=user_id, org_id=org_id, role=role, bypass=False)
            job = db.get(ResearchJob, job_id)
            if job is None or job.lease_token != token or job.status != "running":
                return True
            queue_ms = (_now() - job.created_at).total_seconds() * 1000
            from app.services.tinyfish_research import start_tinyfish_research_job
            if job.job_type == "bi_summary":
                from app.services.bi_scheduler import execute_bi_job
                execute_bi_job(db, job, token)
            elif not (job.idempotency_key or "").startswith("workspace:") and start_tinyfish_research_job(db, job=job, user_id=user_id, role=role):
                # Remote research has its own persisted run ID and polling state.
                # Do not reclaim/restart the non-idempotent provider call.
                if job.lease_token == token:
                    job.lease_token = None
                    job.lease_expires_at = None
                    db.commit()
            else:
                from app.services.ask_store import execute_ask_job
                dataset_id = None
                params = job.query_params or {}
                if job.idempotency_key and job.idempotency_key.startswith("monitor:") and params.get("monitor_dataset_id"):
                    candidate = db.query(DatasetDefinition).filter_by(id=uuid.UUID(params["monitor_dataset_id"]),
                        organization_id=org_id, user_id=user_id).first()
                    if candidate is None or str((candidate.filters_json or {}).get("monitor_rule_id")) != params.get("monitor_rule_id"):
                        raise RuntimeError("Scheduled research dataset is unavailable")
                    dataset_id = candidate.id
                execute_ask_job(db, job=job, org_id=org_id, user_id=user_id,
                                role=role, lease_token=token, dataset_id=dataset_id)
    except Exception as exc:
        outcome = "failed"
        logger.warning("ASK background execution failed (%s)", type(exc).__name__, extra={"job_id": str(job_id)})
        with get_admin_session() as db:
            job = db.query(ResearchJob).filter(ResearchJob.id == job_id).with_for_update().first()
            if job and job.lease_token == token and job.status == "running":
                job.lease_token = None
                job.lease_expires_at = None
                if job.execution_attempts >= MAX_ATTEMPTS:
                    apply_state_transition(
                        db,
                        job,
                        "status",
                        "failed",
                        workflow="ask_job",
                        actor_role="worker",
                        resource_type="research_job",
                        resource_id=job.id,
                        actor_user_id=job.requested_by_user_id,
                        actor_org_id=job.organization_id,
                        metadata={"trigger": "background_exception", "attempts": job.execution_attempts},
                    )
                    job.error_message = "Research failed after repeated attempts."
                    job.completed_at = _now()
                    from app.services.monitor_scheduler import finish_research_monitor
                    finish_research_monitor(db, job)
                else:
                    apply_state_transition(
                        db,
                        job,
                        "status",
                        "queued",
                        workflow="ask_job",
                        actor_role="worker",
                        resource_type="research_job",
                        resource_id=job.id,
                        actor_user_id=job.requested_by_user_id,
                        actor_org_id=job.organization_id,
                        metadata={"trigger": "background_retry", "attempts": job.execution_attempts},
                    )
                    job.next_attempt_at = _now() + timedelta(minutes=2 ** job.execution_attempts)
                db.commit()
    finally:
        from app.services.performance_metrics import record_job
        record_job(outcome, queue_ms, (time.perf_counter() - started) * 1000)
    return True
