"""Platform-wide administration. Responses intentionally omit private job and provider content."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_rls_db, require_roles
from app.core.state_machine import apply_state_transition
from app.models import (
    RFQ,
    AnalyticsEvent,
    AuditLog,
    Company,
    MarketplaceQualityReview,
    Membership,
    OperationalAlert,
    OrderRecord,
    Organization,
    OrgQuota,
    Product,
    Quote,
    RefreshToken,
    ResearchJob,
    UsageRecord,
    User,
    VerificationRecord,
)
from app.services.admin_operations import alert_rows, count, grouped, health_snapshot, now_utc, sync_alerts
from app.services.audit import record_audit_log

router = APIRouter(prefix="/admin/operations", tags=["admin-operations"])


def admin_scope(auth: AuthContext, db: Session):
    # Only called after require_roles("admin"). Never use this scope for private content.
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=True)


def date_window(start: date | None, end: date | None):
    end = end or now_utc().date()
    start = start or date.fromordinal(max(date.min.toordinal(), end.toordinal() - 29))
    if end < start or (end - start).days > 365 or end == date.max:
        raise HTTPException(422, "Choose a date range of up to 366 days.")
    return datetime.combine(start, time.min, timezone.utc), datetime.combine(end + timedelta(days=1), time.min, timezone.utc)


def daily(db, model, start, end, *conditions):
    day = func.date(timezone_day(model.created_at))
    return [{"date": str(d), "count": n} for d, n in db.execute(
        select(day, func.count()).select_from(model).where(model.created_at >= start, model.created_at < end, *conditions)
        .group_by(day).order_by(day)
    )]


def timezone_day(column):
    return func.timezone(literal_column("'UTC'"), column)


@router.get("/overview")
def overview(start: date | None = None, end: date | None = None,
             auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    begin, stop = date_window(start, end)
    admin_scope(auth, db)
    # Operational records are aggregated independently of optional, consent-gated telemetry.
    org_types = grouped(db, Organization, Organization.org_type, Organization.is_demo.is_(False))
    def registered_role(role):
        return db.scalar(select(func.count(func.distinct(User.id))).join(Membership, Membership.user_id == User.id)
                         .where(Membership.role == role, User.is_demo.is_(False), User.deleted_at.is_(None))) or 0

    return {"checked_at": now_utc(), "range": {"start": begin.date(), "end": (stop - timedelta(days=1)).date()},
            "totals": {"users": count(db, User, User.is_demo.is_(False), User.deleted_at.is_(None)),
                       "buyers": registered_role("buyer"), "suppliers": registered_role("supplier"),
                       "organizations": org_types,
                       "listings": count(db, Product, Product.moderation_status == "approved", Product.is_demo.is_(False)),
                       "open_rfqs": count(db, RFQ, RFQ.status.in_(["open", "quoted", "negotiating"]), RFQ.is_demo.is_(False)),
                       "agreed_orders": count(db, OrderRecord, OrderRecord.status != "cancelled", OrderRecord.is_demo.is_(False)),
                       "pending_verifications": count(db, VerificationRecord, VerificationRecord.status.in_(["pending", "needs_clarification"]), VerificationRecord.is_demo.is_(False)),
                       "quality_reviews": count(db, MarketplaceQualityReview, MarketplaceQualityReview.status.in_(["pending", "needs_clarification"]))},
            "trends": {"registrations": daily(db, User, begin, stop, User.is_demo.is_(False)),
                       "listings": daily(db, Product, begin, stop, Product.is_demo.is_(False)),
                       "rfqs": daily(db, RFQ, begin, stop, RFQ.is_demo.is_(False)),
                       "quotes": daily(db, Quote, begin, stop, Quote.is_demo.is_(False))},
            "commodities": grouped(db, Product, Product.category_slug, Product.is_demo.is_(False), Product.created_at >= begin, Product.created_at < stop),
            "countries": grouped(db, Organization, Organization.country, Organization.is_demo.is_(False), Organization.created_at >= begin, Organization.created_at < stop),
            "consented_events": grouped(db, AnalyticsEvent, AnalyticsEvent.event_name, AnalyticsEvent.consent_granted.is_(True), AnalyticsEvent.created_at >= begin, AnalyticsEvent.created_at < stop),
            "jobs": grouped(db, ResearchJob, ResearchJob.status),
            "usage": [{"provider": p, "metric": m, "quantity": str(q), "estimated_usd": str(c)} for p, m, q, c in db.execute(
                select(UsageRecord.provider_key, UsageRecord.metric_type, func.sum(UsageRecord.quantity),
                       func.sum(UsageRecord.estimated_cost_usd))
                .where(UsageRecord.created_at >= begin, UsageRecord.created_at < stop)
                .group_by(UsageRecord.provider_key, UsageRecord.metric_type).limit(100))],
            "health": health_snapshot(db), "alerts": alert_rows(db)}


@router.post("/refresh-alerts")
def refresh_alerts(auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    admin_scope(auth, db)
    result = sync_alerts(db)
    db.commit()
    return result


class ConfirmAction(BaseModel):
    confirmed: bool = False
    reason: str = Field(min_length=3, max_length=300)


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: uuid.UUID, payload: ConfirmAction, request: Request,
                auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    if not payload.confirmed or len(payload.reason.strip()) < 3:
        raise HTTPException(422, "Confirm the action and provide a reason.")
    admin_scope(auth, db)
    alert = db.scalar(select(OperationalAlert).where(OperationalAlert.id == alert_id).with_for_update())
    if not alert or not alert.active:
        raise HTTPException(404, "Active alert not found.")
    if alert.acknowledged_at:
        raise HTTPException(409, "Alert already acknowledged.")
    alert.acknowledged_at, alert.acknowledged_by = now_utc(), auth.user_id
    record_audit_log(db, action="admin.alert_acknowledged", resource_type="operational_alert", resource_id=str(alert.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
                     metadata={"reason": payload.reason.strip()})
    db.commit()
    return {"status": "acknowledged"}


@router.get("/users")
def users(q: str = Query(default="", max_length=100), page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
          auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    admin_scope(auth, db)
    conditions = [User.deleted_at.is_(None)]
    if q.strip():
        conditions.append(or_(User.full_name.icontains(q.strip(), autoescape=True), User.email.icontains(q.strip(), autoescape=True)))
    total = count(db, User, *conditions)
    rows = list(db.scalars(select(User).where(*conditions).order_by(User.created_at.desc(), User.id).offset((page-1)*size).limit(size)))
    memberships = {}
    for uid, oid, role, name in db.execute(select(Membership.user_id, Membership.organization_id, Membership.role, Organization.name)
        .join(Organization, Organization.id == Membership.organization_id).where(Membership.user_id.in_([u.id for u in rows]))):
        access = {"admin": ["Platform operations", "Moderation"], "moderator": ["Moderation"],
                  "buyer": ["Buyer workflows"], "supplier": ["Supplier workflows"]}
        memberships.setdefault(uid, []).append({"organization_id": oid, "organization": name, "role": role,
                                                 "access": access.get(role, [])})
    return {"total": total, "page": page, "size": size, "items": [{"id": u.id, "name": u.full_name, "email": u.email,
            "active": u.is_active, "is_demo": u.is_demo, "created_at": u.created_at, "memberships": memberships.get(u.id, []),
            "can_change": u.id != auth.user_id and not any(m["role"] in {"admin", "moderator"} for m in memberships.get(u.id, []))} for u in rows]}


class UserAction(ConfirmAction):
    active: bool


@router.patch("/users/{user_id}")
def set_user_status(user_id: uuid.UUID, payload: UserAction, request: Request,
                    auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    if not payload.confirmed or len(payload.reason.strip()) < 3:
        raise HTTPException(422, "Confirm the action and provide a reason.")
    admin_scope(auth, db)
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not user or user.deleted_at:
        raise HTTPException(404, "Account not found.")
    privileged = db.scalar(select(Membership.id).where(Membership.user_id == user_id, Membership.role.in_(["admin", "moderator"])).limit(1))
    if user_id == auth.user_id or privileged:
        raise HTTPException(403, "Privileged accounts cannot be changed here.")
    if user.is_active == payload.active:
        raise HTTPException(409, "Account already has that status.")
    user.is_active = payload.active
    if not payload.active:
        db.query(RefreshToken).filter(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).update({"revoked_at": now_utc()})
    record_audit_log(db, action="admin.user_status_changed", resource_type="user", resource_id=str(user_id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
                     metadata={"active": payload.active, "reason": payload.reason.strip()})
    db.commit()
    return {"active": user.is_active}


@router.get("/companies")
def companies(verification: str | None = Query(None, pattern="^(unverified|pending|verified|rejected|expired)$"),
              page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
              auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    from app.services.marketplace_quality import (
        IDENTITY_TYPES,
        REVIEW_INTERVAL,
        current_verification_filter,
        public_trust,
    )
    admin_scope(auth, db)
    # Filter current evidence-derived status before paging.
    conditions = []
    if verification:
        def has_record(*criteria):
            return Company.id.in_(select(VerificationRecord.company_id).where(
                VerificationRecord.verification_type.in_(IDENTITY_TYPES), *criteria))

        today = now_utc().date()
        expired = func.coalesce((VerificationRecord.expires_at < today) |
                                (func.date(VerificationRecord.reviewed_at) < today - REVIEW_INTERVAL), False)
        reviewed = VerificationRecord.reviewer_user_id.is_not(None) & VerificationRecord.reviewed_at.is_not(None)
        state = case(
            (has_record(current_verification_filter()), "verified"),
            (has_record(VerificationRecord.status.in_(["pending", "needs_clarification"]) |
                        ((VerificationRecord.status == "verified") & (~reviewed | (~expired & ~current_verification_filter(include_documents=True))))), "pending"),
            (has_record((VerificationRecord.status == "expired") |
                        ((VerificationRecord.status == "verified") & reviewed & expired)), "expired"),
            (has_record(VerificationRecord.status == "rejected"), "rejected"),
            else_="unverified",
        )
        conditions.append(state == verification)
    total = count(db, Company, *conditions)
    rows = list(db.scalars(select(Company).where(*conditions).order_by(Company.created_at.desc(), Company.id).offset((page-1)*size).limit(size)))
    trust = public_trust(db, [c.id for c in rows])
    return {"total": total, "page": page, "size": size, "items": [{"id": c.id, "name": c.display_name,
            "type": c.company_type, "country": c.country, "verification": trust.get(c.id, {}).get("status", "unverified"),
            "moderation": c.moderation_status, "claims": [{k: v for k, v in claim.items() if k != "source_url"}
            for claim in trust.get(c.id, {}).get("claims", [])], "is_demo": c.is_demo} for c in rows]}


@router.get("/jobs")
def jobs(page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
         status: str | None = Query(None, pattern="^(queued|running|completed|partial|failed|cancelled)$"),
         auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    admin_scope(auth, db)
    conditions = [ResearchJob.status == status] if status else []
    total = count(db, ResearchJob, *conditions)
    rows = list(db.scalars(select(ResearchJob).where(*conditions).order_by(ResearchJob.created_at.desc(), ResearchJob.id).offset((page-1)*size).limit(size)))
    ids = [str(j.id) for j in rows]
    history = {}
    if ids:
        ranked = (select(AuditLog.resource_id, AuditLog.created_at, AuditLog.metadata_json,
                         func.row_number().over(partition_by=AuditLog.resource_id,
                                                order_by=AuditLog.created_at.desc()).label("rank"))
                  .where(AuditLog.resource_type == "research_job", AuditLog.action == "state_transition",
                         AuditLog.resource_id.in_(ids)).subquery())
        for ident, at, meta in db.execute(select(ranked.c.resource_id, ranked.c.created_at, ranked.c.metadata_json)
                                           .where(ranked.c.rank <= 5).order_by(ranked.c.created_at.desc())):
            state = (meta or {}).get("new_state")
            if state in {"queued", "running", "completed", "partial", "failed", "cancelled"}:
                history.setdefault(ident, []).append({"status": state, "at": at})
    settings = get_settings()
    return {"total": total, "page": page, "size": size, "items": [{"id": j.id, "status": j.status,
            "attempts": j.execution_attempts, "created_at": j.created_at, "updated_at": j.updated_at,
            "history": history.get(str(j.id), []),
            "provider": j.provider_used if j.provider_used in {"fallback", "ollama", "tinyfish_research", "openai_compatible"} else "other",
            "cancel_requested": j.cancel_requested, "can_cancel": j.job_type.startswith("ask_") and j.status == "queued"
              and not (j.idempotency_key or "").startswith("monitor:") and not (j.query_params or {}).get("tinyfish_research"),
            "can_retry": j.job_type.startswith("ask_") and j.status == "failed" and not settings.ASK_ALLOW_PAID_PROVIDERS
              and not settings.TINYFISH_ENABLED and j.provider_used in {"fallback", "ollama"}
              and not (j.idempotency_key or "").startswith("monitor:")
              and not (j.query_params or {}).get("tinyfish_research")}
            for j in rows]}


@router.post("/jobs/{job_id}/{action}")
def job_action(job_id: uuid.UUID, action: str, payload: ConfirmAction, request: Request,
               auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    if not payload.confirmed or len(payload.reason.strip()) < 3 or action not in {"retry", "cancel"}:
        raise HTTPException(422, "Confirm a supported action and provide a reason.")
    admin_scope(auth, db)
    job = db.scalar(select(ResearchJob).where(ResearchJob.id == job_id).with_for_update())
    if not job or not job.job_type.startswith("ask_"):
        raise HTTPException(404, "Research job not found.")
    if (job.query_params or {}).get("tinyfish_research") or (job.idempotency_key or "").startswith("monitor:"):
        raise HTTPException(409, "Use the owning workspace for managed or external jobs.")
    if action == "retry":
        settings = get_settings()
        if (job.status != "failed" or settings.ASK_ALLOW_PAID_PROVIDERS or settings.TINYFISH_ENABLED
                or job.provider_used not in {"fallback", "ollama"}):
            raise HTTPException(409, "Retry requires a failed job and paid providers disabled.")
        member = db.scalar(select(Membership.id).join(User, User.id == Membership.user_id).where(
            Membership.user_id == job.requested_by_user_id, Membership.organization_id == job.organization_id,
            User.is_active.is_(True), User.deleted_at.is_(None)).limit(1))
        if not member:
            raise HTTPException(409, "The requesting account no longer has access to this organization.")
        quota = db.scalar(select(OrgQuota).where(OrgQuota.organization_id == job.organization_id).with_for_update())
        if not quota or quota.daily_ai_jobs_used >= quota.daily_ai_jobs_limit:
            raise HTTPException(429, "Organization research quota unavailable.")
        quota.daily_ai_jobs_used += 1
        job.execution_attempts, job.cancel_requested = 0, False
        job.completed_at, job.error_message, job.next_attempt_at, job.result_summary = None, None, None, None
        job.lease_token, job.lease_expires_at = None, None
        params = dict(job.query_params or {})
        params["dispatch_mode"] = "worker_cron"
        job.query_params = params
    elif job.status != "queued":
        raise HTTPException(409, "Only queued local jobs can be cancelled here.")
    else:
        job.cancel_requested = True
        job.completed_at = now_utc()
    apply_state_transition(db, job, "status", "queued" if action == "retry" else "cancelled", workflow="ask_job",
                           actor_role="admin", resource_type="research_job", resource_id=job.id,
                           actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
                           metadata={"trigger": "admin_" + action, "reason": payload.reason.strip()})
    db.commit()
    return {"status": job.status}


@router.get("/audit")
def audit(action: str | None = Query(None, max_length=100), target: str | None = Query(None, max_length=60),
          page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
          auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    admin_scope(auth, db)
    conditions = []
    if action:
        conditions.append(AuditLog.action == action)
    if target:
        conditions.append(AuditLog.resource_type == target)
    total = count(db, AuditLog, *conditions)
    rows = db.scalars(select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset((page-1)*size).limit(size))
    def decision(meta):
        status = (meta or {}).get("status") or (meta or {}).get("new_state")
        if isinstance(status, str) and status in {"approved", "suspended", "rejected", "pending", "verified", "expired", "needs_clarification", "resolved", "dismissed",
                      "queued", "running", "completed", "partial", "failed", "cancelled"}:
            return status
        if isinstance((meta or {}).get("active"), bool):
            return "active" if meta["active"] else "inactive"
        return None

    return {"total": total, "page": page, "size": size, "items": [{"id": a.id, "actor": a.actor_user_id,
            "action": a.action, "target_type": a.resource_type, "target_id": a.resource_id, "created_at": a.created_at,
            "decision": decision(a.metadata_json)} for a in rows]}
