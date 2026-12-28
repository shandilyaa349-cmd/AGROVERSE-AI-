"""Transactional local billing and entitlement rules. No financial provider calls."""
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import func, text

from app.core.config import get_settings
from app.models.billing import BillingInvoice, BillingRecord, BillingSubscription, BillingUsage
from app.models.compliance import OrgQuota
from app.models.organization import Membership
from app.services.audit import record_audit_log
from app.services.billing_plans import PLANS


def simulation_enabled():
    settings = get_settings()
    return settings.APP_ENV.lower() in {"development", "test"} and settings.BILLING_SIMULATION_ENABLED


def require_simulation():
    if not simulation_enabled():
        raise HTTPException(403, "Billing simulation is disabled in this environment.")


def month_start(now):
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def lock_subscription(db, org_id):
    # One lock orders all usage, plan changes and seat calculations for this organization.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "billing:" + str(org_id)})
    db.flush()
    sub = db.query(BillingSubscription).populate_existing().filter_by(organization_id=org_id).first()
    now = datetime.now(UTC)
    if not sub:
        sub = BillingSubscription(organization_id=org_id, plan="free", status="active", interval="monthly",
                                  currency="INR", period_start=now, period_end=now + timedelta(days=30), overrides={})
        db.add(sub)
        db.flush()
    if (sub.status == "trial" or sub.cancel_at_end) and sub.period_end <= now:
        record_change(db, org_id, None, "expiry:" + sub.period_end.isoformat(), "period_ended",
                      {"plan": sub.plan, "previous_status": sub.status})
        sub.plan, sub.status, sub.cancel_at_end, sub.overrides = "free", "canceled", False, {}
        sub.provider_ref = None
        sub.period_start, sub.period_end = now, now + timedelta(days=30)
    elif sub.plan != "free" and sub.status == "active" and sub.period_end <= now:
        # No automatic collection or renewal in simulation.
        record_change(db, org_id, None, "expiry:" + sub.period_end.isoformat(), "period_past_due", {"plan": sub.plan})
        sub.status = "past_due"
    return sub


def local_research_test_allowance():
    settings = get_settings()
    if settings.APP_ENV.lower() != "development" or not settings.LOCAL_RESEARCH_TEST_ALLOWANCE:
        return 0
    urls = (settings.DATABASE_URL, settings.DATABASE_ADMIN_URL)
    if not all((urlparse(url).hostname or "").lower() in {"localhost", "127.0.0.1", "::1"} for url in urls):
        return 0
    return settings.LOCAL_RESEARCH_TEST_ALLOWANCE


def limits(sub):
    now = datetime.now(UTC)
    period_end = getattr(sub, "period_end", None)
    period_valid = period_end is not None and period_end > now
    revoked = getattr(sub, "revoked_reason", None) is not None
    payment_provider = getattr(sub, "payment_provider", "simulated")
    stripe_sub_id = getattr(sub, "stripe_subscription_id", None)
    is_stripe_entitled = (
        payment_provider == "stripe"
        and bool(stripe_sub_id)
        and sub.status in {"active", "trial", "trialing"}
        and period_valid
        and not revoked
    )
    is_sim_entitled = (
        payment_provider == "simulated"
        and simulation_enabled()
        and sub.status in {"active", "trial", "trialing"}
        and period_valid
        and not revoked
    )
    if sub.plan != "free" and not (is_stripe_entitled or is_sim_entitled):
        sub = BillingSubscription(plan="free", status="active", overrides={})
    plan = PLANS.get(sub.plan, PLANS["free"]) if sub.status in {"active", "trial", "trialing"} else PLANS["free"]
    overrides = sub.overrides if sub.status in {"active", "trial", "trialing"} else {}
    return {"seats": int(overrides.get("seats", plan.seats)),
            "research": max(int(overrides.get("research", plan.research)), local_research_test_allowance()),
            "storage": int(overrides.get("storage", plan.storage)),
            "features": list(PLANS["pro_buyer"].features if overrides.get("legacy") else plan.features), "support": plan.support}


def require_feature(db, org_id, feature):
    sub = lock_subscription(db, org_id)
    if feature not in limits(sub)["features"]:
        raise HTTPException(402, "This feature requires an eligible plan.")


def usage_count(db, org_id, metric, start=None):
    q = db.query(func.coalesce(func.sum(BillingUsage.quantity), 0)).filter_by(organization_id=org_id, metric=metric)
    if start:
        q = q.filter(BillingUsage.created_at >= start)
    return int(q.scalar())


def add_usage(db, org_id, metric, key, quantity=1):
    if not db.query(BillingUsage.id).filter_by(organization_id=org_id, operation_key=key).first():
        db.add(BillingUsage(organization_id=org_id, operation_key=key, metric=metric, quantity=quantity))
        db.flush()


def reserve_research(db, org_id, key):
    sub = lock_subscription(db, org_id)
    if db.query(BillingUsage.id).filter_by(organization_id=org_id, operation_key=key).first():
        return
    now = datetime.now(UTC)
    if usage_count(db, org_id, "research", month_start(now)) >= limits(sub)["research"]:
        reset = month_start(now).replace(day=28) + timedelta(days=4)
        reset = month_start(reset).date().isoformat()
        raise HTTPException(429, f"Monthly research allowance reached. Review Billing and usage; the allowance resets on {reset} UTC.")
    quota = db.query(OrgQuota).filter_by(organization_id=org_id).with_for_update().first()
    if quota:
        if quota.quota_reset_at.date() < now.date():
            quota.daily_ai_jobs_used, quota.quota_reset_at = 0, now
        if quota.daily_ai_jobs_used >= quota.daily_ai_jobs_limit:
            raise HTTPException(429, "Daily research safety limit reached.")
        quota.daily_ai_jobs_used += 1
    add_usage(db, org_id, "research", key)


def guard_storage(db, org_id, size):
    sub = lock_subscription(db, org_id)
    quota = db.query(OrgQuota).filter_by(organization_id=org_id).with_for_update().first()
    if not quota or quota.storage_bytes_used + size > limits(sub)["storage"]:
        raise HTTPException(429, "Organization storage allowance reached.")


def record_change(db, org_id, actor, key, kind, data, request=None):
    db.add(BillingRecord(organization_id=org_id, actor_id=actor, operation_key=key, kind=kind, data=data))
    record_audit_log(db, action="billing." + kind, resource_type="billing", resource_id=str(org_id),
                     actor_user_id=actor, actor_org_id=org_id, request=request, metadata={"operation": key})


def billing_manager(auth):
    from app.services.workspace_policy import permits
    if auth.role == "moderator" or not (auth.role == "admin" or permits(auth.membership, "billing.manage")):
        raise HTTPException(403, "Organization billing manager access required.")


def billing_viewer(auth):
    from app.services.workspace_policy import permits
    if auth.role == "moderator" or not (auth.role == "admin" or permits(auth.membership, "billing.read")):
        raise HTTPException(403, "Organization billing access required.")


def snapshot(db, org_id):
    from app.services.stripe_billing import stripe_enabled

    sub = lock_subscription(db, org_id)
    quota = db.query(OrgQuota).filter_by(organization_id=org_id).first()
    return {"plan": sub.plan, "status": sub.status, "interval": sub.interval, "currency": sub.currency,
            "period_start": sub.period_start, "period_end": sub.period_end, "cancel_at_end": sub.cancel_at_end,
            "payment_provider": getattr(sub, "payment_provider", "simulated"),
            "revoked_reason": getattr(sub, "revoked_reason", None),
            "stripe_enabled": stripe_enabled(),
            "limits": limits(sub), "local_research_test_allowance": local_research_test_allowance(),
            "legacy": bool(sub.overrides.get("legacy")),
            "usage": {"research": usage_count(db, org_id, "research", month_start(datetime.now(UTC))),
                      "documents": usage_count(db, org_id, "document", month_start(datetime.now(UTC))),
                      "storage": quota.storage_bytes_used if quota else 0,
                      "seats": db.query(func.count(Membership.id)).filter_by(organization_id=org_id).scalar()},
            "simulation": simulation_enabled()}


def change_plan(db, auth, plan, interval, currency, key, request=None):
    require_simulation()
    billing_manager(auth)
    sub = lock_subscription(db, auth.org_id)
    old = db.query(BillingRecord).filter_by(organization_id=auth.org_id, operation_key=key).first()
    payload = {"plan": plan, "interval": interval, "currency": currency}
    if old:
        if old.kind != "plan_changed" or old.data != payload:
            raise HTTPException(409, "Idempotency key already used for a different action.")
        return snapshot(db, auth.org_id)
    if plan == "enterprise":
        raise HTTPException(403, "Enterprise contracts require staff configuration.")
    from app.services.workspace_reviews import consume_review
    consume_review(db, auth.org_id, "billing_plan", f"{plan}:{interval}:{currency}", payload)
    if sub.plan == plan and sub.interval == interval and sub.currency == currency and sub.status == "active" and not sub.cancel_at_end:
        record_change(db, auth.org_id, auth.user_id, key, "plan_changed", payload, request)
        return snapshot(db, auth.org_id)
    target = PLANS[plan]
    seats = db.query(func.count(Membership.id)).filter_by(organization_id=auth.org_id).scalar()
    quota = db.query(OrgQuota).filter_by(organization_id=auth.org_id).first()
    if seats > target.seats or quota and quota.storage_bytes_used > target.storage:
        raise HTTPException(409, "Reduce seats or storage before changing to this plan.")
    if usage_count(db, auth.org_id, "research", month_start(datetime.now(UTC))) > target.research:
        raise HTTPException(409, "Current monthly research usage exceeds the selected plan.")
    now = datetime.now(UTC)
    sub.plan, sub.interval, sub.currency, sub.status = plan, interval, currency, "active"
    sub.period_start, sub.period_end = now, now + timedelta(days=365 if interval == "annual" else 30)
    sub.cancel_at_end, sub.overrides = False, {"seats": target.seats}
    if quota:
        quota.storage_bytes_limit = target.storage
    record_change(db, auth.org_id, auth.user_id, key, "plan_changed", payload, request)
    amount = target.price(currency, interval)
    if amount:
        from app.services.billing_provider import provider

        result = provider.checkout(auth.org_id, amount, currency)
        sub.provider_ref = result.reference
        sub.event_sequence = 0
        invoice_id = uuid.uuid4()
        db.add(BillingInvoice(id=invoice_id, organization_id=auth.org_id, number="SIM-" + invoice_id.hex[:16].upper(),
            currency=currency, amount_minor=amount, status=result.status, simulated=True,
            line_items=[{"description": target.name + " " + interval, "amount_minor": amount}]))
    else:
        sub.provider_ref = None
    db.flush()
    return snapshot(db, auth.org_id)
