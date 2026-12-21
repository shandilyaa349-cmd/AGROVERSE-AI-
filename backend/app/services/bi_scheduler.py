"""Schedule BI work through the existing leased research queue. No provider calls."""
import logging
import uuid
from datetime import UTC, datetime, timedelta

from app.core.database import get_admin_session
from app.core.state_machine import apply_state_transition
from app.models.business_intelligence import BIArtifact
from app.models.intelligence import ResearchJob
from app.services.ai_workspace import active_member
from app.services.business_intelligence import Filters, dashboard, supplier_profiles
from app.services.workspace_policy import permits

logger = logging.getLogger("agroverse.bi_scheduler")


def run_bi_tick(limit=10):
    """Enqueue due summaries atomically. Row locks prevent duplicate scheduling."""
    count = 0
    with get_admin_session() as db:
        now = datetime.now(UTC)
        due = (db.query(BIArtifact).filter(BIArtifact.kind == "schedule", BIArtifact.status == "active",
               BIArtifact.next_at <= now).order_by(BIArtifact.next_at).with_for_update(skip_locked=True).limit(limit).all())
        for row in due:
            member = active_member(db, row.organization_id, row.user_id)
            if not member or not permits(member, "research.run") or not all(
                permits(member, p) for p in ("rfq.read", "quote.read", "order.read")
            ):
                row.status = "paused"
                row.data = {**row.data, "last_error": "Scheduling permission was removed."}
                continue
            key = f"schedule:{row.id}:{int(row.next_at.timestamp())}"
            existing = db.query(BIArtifact.id).filter_by(organization_id=row.organization_id,
                user_id=row.user_id, kind="run", key=key).first()
            if not existing:
                run_id = uuid.uuid4()
                job = ResearchJob(organization_id=row.organization_id, requested_by_user_id=row.user_id,
                    job_type="bi_summary", status="queued", provider_used="local_sql",
                    query_params={"dispatch_mode": "worker_cron", "bi_run_id": str(run_id)},
                    idempotency_key="bi:" + key)
                db.add(job)
                db.flush()
                db.add(BIArtifact(id=run_id, organization_id=row.organization_id, user_id=row.user_id,
                    kind="run", key=key, name=row.name, status="active",
                    data={"schedule_id": str(row.id), "job_id": str(job.id)}))
                count += 1
            row.next_at = now + timedelta(minutes=row.interval_minutes)
        db.commit()
    return count


def execute_bi_job(db, job, token):
    """Execute only under the current lease and the requester's current permissions."""
    from app.core.database import set_rls_context

    db.refresh(job, with_for_update=True)
    if job.lease_token != token or job.status != "running":
        db.rollback()
        return
    run_id = uuid.UUID(job.query_params["bi_run_id"])
    run = db.query(BIArtifact).filter_by(id=run_id, organization_id=job.organization_id,
                                        user_id=job.requested_by_user_id, kind="run").with_for_update().first()
    member = active_member(db, job.organization_id, job.requested_by_user_id)
    schedule = None
    if run:
        schedule = db.query(BIArtifact).filter_by(id=uuid.UUID(run.data["schedule_id"]),
            organization_id=job.organization_id, user_id=job.requested_by_user_id, kind="schedule").first()
    allowed = member and permits(member, "research.run") and all(
        permits(member, p) for p in ("rfq.read", "quote.read", "order.read"))
    if not allowed or not schedule or schedule.status != "active" or job.cancel_requested:
        apply_state_transition(db, job, "status", "cancelled", workflow="ask_job", actor_role="worker",
            resource_type="research_job", resource_id=job.id, actor_user_id=job.requested_by_user_id,
            actor_org_id=job.organization_id, metadata={"trigger": "bi_authorization"})
        if run:
            run.status = "finished"
        job.completed_at = datetime.now(UTC)
        job.lease_token = job.lease_expires_at = None
        db.commit()
        return
    if schedule.data.get("insight") == "documents" and not permits(member, "documents.read"):
        raise PermissionError("Document permission removed.")
    now = datetime.now(UTC)
    days = schedule.data["window_days"]
    filters = Filters.model_validate({**schedule.data["filters"], "start": now.date() - timedelta(days=days-1),
                                     "end": now.date()})
    set_rls_context(db, user_id=job.requested_by_user_id, org_id=job.organization_id, role=member.role)
    data = dashboard(db, job.organization_id, job.requested_by_user_id, member, filters, financial=False)
    required = [p for p in ("documents.read", "research.read") if permits(member, p)]
    insight = schedule.data.get("insight", "procurement")
    profiles = supplier_profiles(db, job.organization_id, member, filters)["items"] if insight == "suppliers" else []
    run.data = {**run.data, "required": required, "insight": insight, "suppliers": profiles,
        "external_trade": data["external_trade"] if insight == "trade_lanes" else [],
        "filters": data["filters"], "metrics": data["metrics"], "definitions": data["definitions"],
        "generated_at": data["generated_at"]}
    run.status = "completed"
    apply_state_transition(db, job, "status", "completed", workflow="ask_job", actor_role="worker",
        resource_type="research_job", resource_id=job.id, actor_user_id=job.requested_by_user_id,
        actor_org_id=job.organization_id, metadata={"trigger": "bi_summary"})
    job.result_summary = {"bi_run_id": str(run.id)}
    job.completed_at = now
    job.lease_token = job.lease_expires_at = None
    db.commit()
