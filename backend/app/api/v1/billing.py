"""Local-only subscription management and authorized billing views."""
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, text

from app.core.config import get_settings
from app.core.database import get_admin_session, set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_roles
from app.models.billing import (
    BillingInvoice,
    BillingRecord,
    BillingSubscription,
    BillingWebhook,
)
from app.services.billing import (
    billing_manager,
    billing_viewer,
    change_plan,
    lock_subscription,
    record_change,
    require_simulation,
    simulation_enabled,
    snapshot,
)
from app.services.billing_plans import PLANS, plan_preview
from app.services.billing_provider import provider

router = APIRouter(prefix="/billing", tags=["billing"])
PlanId = Literal["free", "pro_buyer", "pro_supplier", "enterprise"]
Interval = Literal["monthly", "annual"]
Currency = Literal["INR", "USD"]


def scope(db, auth):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def operation_key(value):
    if not value or len(value) > 100 or not all(c.isalnum() or c in "-_:" for c in value):
        raise HTTPException(422, "Supply a valid Idempotency-Key.")
    return "action:" + value


class SeatInvite(BaseModel):
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    role: Literal["buyer", "supplier"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@router.get("/seats")
def seats(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    from app.models.organization import Membership, User

    billing_manager(auth)
    scope(db, auth)
    return [{"membership_id": str(m.id), "name": u.full_name, "role": m.role, "primary": m.is_primary}
            for m, u in db.query(Membership, User).join(User, User.id == Membership.user_id)
            .filter(Membership.organization_id == auth.org_id).all()]


@router.get("/organizations")
def organizations(auth: AuthContext = Depends(get_current_auth)):
    from app.models.organization import Membership, Organization

    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        return [{"id": str(o.id), "name": o.name, "role": m.role} for m, o in
                db.query(Membership, Organization).join(Organization, Organization.id == Membership.organization_id)
                .filter(Membership.user_id == auth.user_id).all()]


@router.post("/organizations/{org_id}/switch")
def switch_organization(org_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth)):
    from app.api.v1.auth import _issue_session_tokens
    from app.models.organization import Membership, Organization

    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        member = db.query(Membership).filter_by(organization_id=org_id, user_id=auth.user_id).first()
        org = db.get(Organization, org_id)
        if not member or not org or (org.is_demo and get_settings().APP_ENV.lower() == "production"):
            raise HTTPException(404, "Organization membership not found.")
        access, refresh = _issue_session_tokens(db, user_id=auth.user_id, org_id=org_id, role=member.role)
        db.commit()
        return {"access_token": access, "refresh_token": refresh}


@router.post("/seats/invitations")
def invite_seat(payload: SeatInvite, request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    from app.models.organization import Membership
    from app.services.billing import limits

    require_simulation()
    billing_manager(auth)
    scope(db, auth)
    sub = lock_subscription(db, auth.org_id)
    count = db.query(func.count(Membership.id)).filter_by(organization_id=auth.org_id).scalar()
    if count >= limits(sub)["seats"]:
        raise HTTPException(409, "No organization seats are available.")
    key = operation_key(idempotency_key)
    if db.query(BillingRecord.id).filter_by(organization_id=auth.org_id, operation_key=key).first():
        raise HTTPException(409, "Invitation tokens are shown once. Create a new invitation if needed.")
    token = secrets.token_urlsafe(32)
    record_change(db, auth.org_id, auth.user_id, key, "seat_invited",
                  {"token_hash": digest(token), "email_hash": digest(payload.email.strip().lower()),
                   "role": payload.role, "expires": (datetime.now(UTC) + timedelta(days=7)).isoformat()}, request)
    db.commit()
    return {"token": token, "expires_in_days": 7, "delivery": "manual"}


class SeatAccept(BaseModel):
    token: str = Field(min_length=30, max_length=100)


@router.post("/seats/accept")
def accept_seat(payload: SeatAccept, request: Request, auth: AuthContext = Depends(get_current_auth)):
    from app.api.v1.auth import _issue_session_tokens
    from app.models.organization import Membership

    require_simulation()
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        invite = db.query(BillingRecord).filter(BillingRecord.kind == "seat_invited",
            BillingRecord.data["token_hash"].as_string() == digest(payload.token)).first()
        if not invite or not secrets.compare_digest(invite.data["email_hash"], digest(auth.user.email.strip().lower())):
            raise HTTPException(404, "Invitation not found.")
        if not auth.user.is_verified_email:
            raise HTTPException(403, "Verify your account email before accepting an invitation.")
        sub = lock_subscription(db, invite.organization_id)
        if datetime.fromisoformat(invite.data["expires"]) <= datetime.now(UTC):
            raise HTTPException(409, "Invitation expired.")
        used_key = "seat-accept:" + str(invite.id)
        if db.query(BillingRecord.id).filter_by(organization_id=invite.organization_id, operation_key=used_key).first():
            raise HTTPException(409, "Invitation already used.")
        if db.query(Membership).filter_by(organization_id=invite.organization_id, user_id=auth.user_id).first():
            raise HTTPException(409, "You already belong to this organization.")
        from app.services.billing import limits

        count = db.query(func.count(Membership.id)).filter_by(organization_id=invite.organization_id).scalar()
        if count >= limits(sub)["seats"]:
            raise HTTPException(409, "No organization seats are available.")
        db.add(Membership(organization_id=invite.organization_id, user_id=auth.user_id, role=invite.data["role"],
                          workspace_role="team_member", is_primary=False))
        record_change(db, invite.organization_id, auth.user_id, used_key, "seat_accepted", {"invite_id": str(invite.id)}, request)
        access, refresh = _issue_session_tokens(db, user_id=auth.user_id, org_id=invite.organization_id, role=invite.data["role"])
        db.commit()
        return {"access_token": access, "refresh_token": refresh}


@router.delete("/seats/{membership_id}")
def remove_seat(membership_id: uuid.UUID, request: Request,
                idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    from app.models.organization import Membership

    require_simulation()
    billing_manager(auth)
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    key = operation_key(idempotency_key)
    data = {"membership_id": str(membership_id)}
    if not prior(db, auth.org_id, key, "seat_removed", data):
        member = db.query(Membership).filter_by(id=membership_id, organization_id=auth.org_id).first()
        if not member:
            raise HTTPException(404, "Seat not found.")
        if member.is_primary or member.workspace_role == "owner" or member.user_id == auth.user_id or member.role == "admin":
            raise HTTPException(403, "The primary or administrator seat cannot be removed here.")
        db.delete(member)
        record_change(db, auth.org_id, auth.user_id, key, "seat_removed", data, request)
    db.commit()
    return {"status": "removed"}


def prior(db, org, key, kind, data):
    row = db.query(BillingRecord).filter_by(organization_id=org, operation_key=key).first()
    if row and (row.kind != kind or row.data != data):
        raise HTTPException(409, "Idempotency key already used for a different action.")
    return bool(row)


@router.get("/plans")
def plans():
    preview = simulation_enabled()
    rows = plan_preview()
    if not preview:
        for row in rows:
            row.pop("prices")
    return {"preview": preview, "plans": rows, "live_payments": False}


@router.get("/subscription")
def subscription(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    from app.services.workspace_policy import permits
    billing_viewer(auth)
    scope(db, auth)
    result = snapshot(db, auth.org_id)
    result["can_manage"] = auth.role != "moderator" and (permits(auth.membership, "billing.manage") or auth.role == "admin")
    result["can_view"] = auth.role != "moderator" and (permits(auth.membership, "billing.read") or auth.role == "admin")
    db.commit()
    return result


class PlanChange(BaseModel):
    plan: PlanId
    interval: Interval = "monthly"
    currency: Currency = "INR"


@router.post("/subscription/plan")
def select_plan(payload: PlanChange, request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    result = change_plan(db, auth, payload.plan, payload.interval, payload.currency, operation_key(idempotency_key), request)
    db.commit()
    return result


class TrialRequest(BaseModel):
    plan: Literal["pro_buyer", "pro_supplier"]


@router.post("/subscription/trial")
def start_trial(payload: TrialRequest, request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    require_simulation()
    billing_manager(auth)
    scope(db, auth)
    sub = lock_subscription(db, auth.org_id)
    key = operation_key(idempotency_key)
    data = {"plan": payload.plan}
    if not prior(db, auth.org_id, key, "trial_started", data):
        if sub.plan != "free" or db.query(BillingRecord.id).filter_by(organization_id=auth.org_id, kind="trial_started").first():
            raise HTTPException(409, "A trial is unavailable for this organization.")
        from app.services.workspace_reviews import consume_review
        consume_review(db, auth.org_id, "billing_trial", payload.plan, data)
        now = datetime.now(UTC)
        sub.plan, sub.status, sub.period_start, sub.period_end = payload.plan, "trial", now, now + timedelta(days=14)
        sub.cancel_at_end, sub.overrides = False, {"seats": PLANS[payload.plan].seats}
        from app.models.compliance import OrgQuota

        quota = db.query(OrgQuota).filter_by(organization_id=auth.org_id).with_for_update().first()
        if quota:
            quota.storage_bytes_limit = PLANS[payload.plan].storage
        record_change(db, auth.org_id, auth.user_id, key, "trial_started", data, request)
    result = snapshot(db, auth.org_id)
    db.commit()
    return result


@router.post("/subscription/cancel")
def cancel(request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key"),
           auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    require_simulation()
    billing_manager(auth)
    scope(db, auth)
    sub = lock_subscription(db, auth.org_id)
    key = operation_key(idempotency_key)
    if not prior(db, auth.org_id, key, "renewal_canceled", {}):
        if sub.plan == "free":
            raise HTTPException(409, "The Free plan has no renewal to cancel.")
        if sub.cancel_at_end:
            raise HTTPException(409, "Renewal is already canceled.")
        from app.services.workspace_reviews import consume_review, proposal, rule_enabled
        if rule_enabled(db, auth.org_id, "billing_cancel"):
            review_data, _ = proposal(db, auth.org_id, "billing_cancel", "renewal")
            consume_review(db, auth.org_id, "billing_cancel", "renewal", review_data)
        sub.cancel_at_end = True
        record_change(db, auth.org_id, auth.user_id, key, "renewal_canceled", {}, request)
    result = snapshot(db, auth.org_id)
    db.commit()
    return result


def invoice_data(row):
    return {"id": str(row.id), "number": row.number, "currency": row.currency, "amount_minor": row.amount_minor,
            "status": row.status, "simulated": row.simulated, "line_items": row.line_items, "created_at": row.created_at}


@router.get("/invoices")
def invoices(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    billing_viewer(auth)
    scope(db, auth)
    rows = db.query(BillingInvoice).filter_by(organization_id=auth.org_id).order_by(BillingInvoice.created_at.desc()).limit(100).all()
    return [invoice_data(row) for row in rows]


@router.get("/invoices/{invoice_id}/download")
def download_invoice(invoice_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    billing_viewer(auth)
    scope(db, auth)
    row = db.query(BillingInvoice).filter_by(id=invoice_id, organization_id=auth.org_id).first()
    if not row:
        raise HTTPException(404, "Invoice not found.")
    return Response(json.dumps(invoice_data(row), default=str, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="invoice-{row.number}.json"', "Cache-Control": "no-store"})


class RefundRequest(BaseModel):
    invoice_id: uuid.UUID
    reason: str = Field(min_length=5, max_length=500)


@router.post("/refund-requests")
def refund_request(payload: RefundRequest, request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                   auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    require_simulation()
    billing_manager(auth)
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    row = db.query(BillingInvoice).filter_by(id=payload.invoice_id, organization_id=auth.org_id).first()
    if not row:
        raise HTTPException(404, "Invoice not found.")
    key = operation_key(idempotency_key)
    data = {"invoice_id": str(row.id), "reason": payload.reason}
    if not prior(db, auth.org_id, key, "refund_requested", data):
        existing = db.query(BillingRecord).filter(BillingRecord.organization_id == auth.org_id,
            BillingRecord.kind == "refund_requested", BillingRecord.data["invoice_id"].as_string() == str(row.id)).first()
        if existing:
            raise HTTPException(409, "A refund request already exists for this invoice.")
        record_change(db, auth.org_id, auth.user_id, key, "refund_requested", data, request)
        db.flush()
    entry = db.query(BillingRecord).filter_by(organization_id=auth.org_id, operation_key=key).one()
    db.commit()
    return {"id": str(entry.id), "status": "pending_review", "financial_action": False}


class ContractRequest(BaseModel):
    seats: int = Field(ge=1, le=10000)
    research: int = Field(ge=1, le=1000000)
    storage: int = Field(ge=1, le=10**15)
    starts: datetime
    ends: datetime
    reference: str = Field(min_length=2, max_length=100)


class ManualInvoiceRequest(BaseModel):
    currency: Currency
    amount_minor: int = Field(ge=1, le=10**12)
    description: str = Field(min_length=3, max_length=200)


@router.post("/admin/organizations/{org_id}/manual-invoice")
def manual_invoice(org_id: uuid.UUID, payload: ManualInvoiceRequest, request: Request,
                   idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                   auth: AuthContext = Depends(require_roles("admin"))):
    require_simulation()
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        sub = lock_subscription(db, org_id) if db.query(BillingSubscription).filter_by(organization_id=org_id).first() else None
        if not sub or sub.plan != "enterprise":
            raise HTTPException(404, "Enterprise contract not found.")
        key = operation_key(idempotency_key)
        data = payload.model_dump()
        old = db.query(BillingRecord).filter_by(organization_id=org_id, operation_key=key).first()
        if old:
            if old.kind != "invoice_drafted" or old.data.get("request") != data:
                raise HTTPException(409, "Idempotency key already used.")
            return {"invoice_id": old.data["invoice_id"]}
        iid = uuid.uuid4()
        db.add(BillingInvoice(id=iid, organization_id=org_id, number="SIM-" + iid.hex[:16].upper(),
            currency=payload.currency, amount_minor=payload.amount_minor, status="draft", simulated=True,
            line_items=[{"description": payload.description, "amount_minor": payload.amount_minor}]))
        record_change(db, org_id, auth.user_id, key, "invoice_drafted", {"request": data, "invoice_id": str(iid)}, request)
        db.commit()
        return {"invoice_id": str(iid)}


class RefundDecision(BaseModel):
    decision: Literal["approved_for_review", "rejected"]
    reason: str = Field(min_length=5, max_length=500)


@router.get("/admin/refund-requests")
def refund_queue(auth: AuthContext = Depends(require_roles("admin"))):
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        rows = db.query(BillingRecord).filter_by(kind="refund_requested").order_by(BillingRecord.created_at.desc()).limit(100).all()
        return [{"id": str(r.id), "organization_id": str(r.organization_id), "invoice_id": r.data["invoice_id"],
                 "reason": r.data["reason"], "created_at": r.created_at,
                 "reviewed": bool(db.query(BillingRecord.id).filter(BillingRecord.organization_id == r.organization_id,
                    BillingRecord.kind == "refund_reviewed", BillingRecord.data["request_id"].as_string() == str(r.id)).first())}
                for r in rows]


@router.post("/admin/organizations/{org_id}/refund-requests/{request_id}/review")
def review_refund(org_id: uuid.UUID, request_id: uuid.UUID, payload: RefundDecision, request: Request,
                  idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                  auth: AuthContext = Depends(require_roles("admin"))):
    require_simulation()
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        lock_subscription(db, org_id)
        original = db.query(BillingRecord).filter_by(id=request_id, organization_id=org_id, kind="refund_requested").first()
        if not original:
            raise HTTPException(404, "Refund request not found.")
        key = operation_key(idempotency_key)
        data = {**payload.model_dump(), "request_id": str(request_id)}
        if not prior(db, org_id, key, "refund_reviewed", data):
            if db.query(BillingRecord.id).filter(BillingRecord.organization_id == org_id,
                BillingRecord.kind == "refund_reviewed", BillingRecord.data["request_id"].as_string() == str(request_id)).first():
                raise HTTPException(409, "Refund request already reviewed.")
            record_change(db, org_id, auth.user_id, key, "refund_reviewed", data, request)
        db.commit()
        return {"status": payload.decision, "financial_action": False}


@router.get("/admin/revenue")
def revenue(auth: AuthContext = Depends(require_roles("admin"))):
    from app.models.ask import UsageRecord

    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        subs = db.query(BillingSubscription).filter(BillingSubscription.status == "active").all()
        now = datetime.now(UTC)
        paid = [s for s in subs if s.plan != "free" and s.period_end > now]
        mrr: dict[str, float] = {}
        by_plan: dict[str, int] = {}
        for sub in paid:
            if sub.plan not in PLANS:
                continue
            amount = PLANS[sub.plan].price(sub.currency, sub.interval) / (12 if sub.interval == "annual" else 1)
            mrr[sub.currency] = mrr.get(sub.currency, 0) + amount
            by_plan[sub.plan] = by_plan.get(sub.plan, 0) + 1
        trial_starts = db.query(BillingRecord.organization_id.label("org"), func.min(BillingRecord.created_at).label("started")) \
            .filter(BillingRecord.kind == "trial_started").group_by(BillingRecord.organization_id).subquery()
        trials = {r[0] for r in db.query(trial_starts.c.org)}
        converted = {s.organization_id for s in paid} & trials
        ever_converted = db.query(BillingRecord.organization_id).join(trial_starts,
            BillingRecord.organization_id == trial_starts.c.org).filter(BillingRecord.kind == "plan_changed",
            BillingRecord.created_at >= trial_starts.c.started,
            BillingRecord.data["plan"].as_string().in_(["pro_buyer", "pro_supplier", "enterprise"])).distinct().count()
        costs = db.query(UsageRecord.is_estimated, func.sum(UsageRecord.estimated_cost_usd)).group_by(UsageRecord.is_estimated).all()
        from app.core.config import get_settings
        direct_cost = get_settings().BILLING_MONTHLY_DIRECT_COST_USD
        monthly_provider_cost = db.query(func.sum(UsageRecord.estimated_cost_usd)).filter(
            UsageRecord.created_at >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)).scalar()
        margin = None
        if direct_cost is not None and monthly_provider_cost and set(mrr) == {"USD"} and mrr["USD"] > 0 and not by_plan.get("enterprise"):
            usd_mrr = mrr["USD"] / 100
            margin = round((usd_mrr - direct_cost - float(monthly_provider_cost)) / usd_mrr * 100, 2)
        actual = db.query(BillingInvoice.currency, func.sum(BillingInvoice.amount_minor)).filter(
            BillingInvoice.simulated.is_(False), BillingInvoice.status == "paid").group_by(BillingInvoice.currency).all()
        return {"as_of": now, "simulation": simulation_enabled(), "active_subscriptions": len(subs), "paid_by_plan": by_plan,
                "simulated_mrr_minor": mrr, "simulated_arr_minor": {k: v * 12 for k, v in mrr.items()},
                "actual_receipts_minor": dict(actual), "trial_count": len(trials), "converted_currently": len(converted),
                "trial_to_paid_percent": round(ever_converted / len(trials) * 100, 2) if trials else None,
                "cancellation_requests": db.query(func.count(BillingRecord.id)).filter_by(kind="renewal_canceled").scalar(),
                "churn": None, "gross_margin_estimate": margin,
                "provider_cost_usd": {str(estimated): str(cost or 0) for estimated, cost in costs},
                "limitations": "MRR uses draft prices and excludes custom contract pricing. Estimated margin requires USD-only plans, recorded monthly provider costs and configured direct costs. Churn requires historical cohorts."}


@router.post("/admin/organizations/{org_id}/contract")
def configure_contract(org_id: uuid.UUID, payload: ContractRequest, request: Request,
                       idempotency_key: str = Header(default="", alias="Idempotency-Key"),
                       auth: AuthContext = Depends(require_roles("admin"))):
    require_simulation()
    if payload.starts.tzinfo is None or payload.ends.tzinfo is None or payload.ends <= payload.starts:
        raise HTTPException(422, "Use a valid timezone-aware contract period.")
    from app.models.compliance import OrgQuota
    from app.models.organization import Membership, Organization

    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        if not db.get(Organization, org_id):
            raise HTTPException(404, "Organization not found.")
        sub = lock_subscription(db, org_id)
        key = operation_key(idempotency_key)
        data = payload.model_dump(mode="json")
        if not prior(db, org_id, key, "contract_configured", data):
            count = db.query(func.count(Membership.id)).filter_by(organization_id=org_id).scalar()
            quota = db.query(OrgQuota).filter_by(organization_id=org_id).first()
            if count > payload.seats or quota and quota.storage_bytes_used > payload.storage:
                raise HTTPException(409, "Contract allowances are below current usage.")
            if payload.starts > datetime.now(UTC) or payload.ends <= datetime.now(UTC):
                raise HTTPException(422, "Contract must currently be in effect.")
            sub.plan, sub.status, sub.period_start, sub.period_end = "enterprise", "active", payload.starts, payload.ends
            sub.overrides = {"seats": payload.seats, "research": payload.research, "storage": payload.storage,
                             "contract_reference": payload.reference}
            sub.cancel_at_end = False
            if quota:
                quota.storage_bytes_limit = payload.storage
            record_change(db, org_id, auth.user_id, key, "contract_configured", data, request)
        db.commit()
        return {"status": "configured", "simulated": True}


class WebhookEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=5, max_length=100)
    sequence: int = Field(ge=1, le=2**63 - 1)
    status: Literal["active", "past_due", "canceled"]
    period_end: datetime | None = None


@router.post("/webhooks/simulator")
async def simulated_webhook(request: Request, x_billing_timestamp: str = Header(default=""),
                            x_billing_signature: str = Header(default="")):
    require_simulation()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 8192:
            raise HTTPException(413, "Webhook payload too large.")
    raw = bytes(body)
    provider.verify_webhook(raw, x_billing_timestamp, x_billing_signature)
    try:
        event = WebhookEvent.model_validate_json(raw)
    except ValueError as exc:
        raise HTTPException(422, "Invalid webhook event.") from exc
    digest = hashlib.sha256(raw).hexdigest()
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "billing-event:" + event.event_id})
        old = db.get(BillingWebhook, event.event_id)
        if old:
            if old.digest != digest:
                raise HTTPException(409, "Event ID reused with different content.")
            return {"status": "duplicate"}
        sub = db.query(BillingSubscription).filter_by(provider_ref=event.reference).first()
        if not sub:
            raise HTTPException(404, "Simulated subscription not found.")
        sub = lock_subscription(db, sub.organization_id)
        status = "ignored" if event.sequence <= sub.event_sequence or not sub.provider_ref else "processed"
        if status == "processed":
            if event.period_end is not None:
                if event.period_end.tzinfo is None or event.period_end <= datetime.now(UTC):
                    raise HTTPException(422, "Invalid simulated period end.")
                sub.period_end = event.period_end
            if event.status == "active" and sub.period_end <= datetime.now(UTC):
                raise HTTPException(422, "A renewed period end is required.")
            sub.status, sub.event_sequence = event.status, event.sequence
            if event.status == "canceled":
                sub.plan, sub.cancel_at_end, sub.overrides = "free", False, {}
                sub.provider_ref = None
            record_change(db, sub.organization_id, None, "webhook:" + event.event_id, "webhook_applied",
                          {"status": event.status, "sequence": event.sequence})
        db.add(BillingWebhook(event_id=event.event_id, digest=digest, status=status))
        db.commit()
        return {"status": status}


class StripeCheckoutRequest(BaseModel):
    """Strict schema: rejects client-supplied isPaid, user_id, organization_id, price, or amount."""
    model_config = ConfigDict(extra="forbid")

    plan: Literal["pro_buyer", "pro_supplier"]
    interval: Interval = "monthly"


@router.post("/checkout")
def stripe_checkout(
    payload: StripeCheckoutRequest,
    idempotency_key: str = Header(default="", alias="Idempotency-Key"),
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    from app.services.stripe_billing import create_checkout_session

    billing_manager(auth)
    scope(db, auth)
    key = operation_key(idempotency_key)
    result = create_checkout_session(
        db,
        org_id=auth.org_id,
        user_email=auth.user.email,
        plan=payload.plan,
        interval=payload.interval,
        idempotency_key=key,
    )
    db.commit()
    return result


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
):
    from app.services.stripe_billing import process_stripe_event, verify_stripe_webhook

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 262_144:
            raise HTTPException(413, "Stripe webhook payload too large.")
    raw = bytes(body)
    event = verify_stripe_webhook(raw, stripe_signature)
    req_id = getattr(getattr(request, "state", None), "request_id", None)
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        outcome = process_stripe_event(db, event=event, raw_body=raw, request_id=req_id)
        db.commit()
        return {"status": outcome}
