"""Content-bound, single-use approvals for local workspace actions."""
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from app.models.billing import BillingSubscription
from app.models.enterprise import WorkspaceApproval, WorkspaceSettings
from app.models.trade import RFQ, Quote, RFQDraft
from app.services.agent_approvals import content_hash

REVIEW_ACTIONS = {"rfq_publish", "quote_accept", "billing_plan", "billing_trial", "billing_cancel"}


def rule_enabled(db, org_id, action):
    settings = db.get(WorkspaceSettings, org_id)
    if action in {"billing_trial", "billing_cancel"}:
        action = "billing_plan"
    return bool(settings and settings.approval_rules.get(action, False))


def proposal(db, org_id, action, target):
    if action == "rfq_publish":
        try:
            row = db.query(RFQDraft).filter_by(id=UUID(target), organization_id=org_id).first()
        except (ValueError, TypeError):
            row = None
        if not row or row.published_rfq_id:
            raise HTTPException(404, "Unpublished RFQ draft not found.")
        fields = ("title", "category_slug", "hs_code", "description", "quantity", "unit", "destination_country",
                  "origin_country_preference", "incoterm", "delivery_date", "delivery_timeline", "target_price_usd")
        return {"draft_id": str(row.id), "data": row.data}, {key: row.data.get(key) for key in fields}
    if action == "quote_accept":
        try:
            row = db.query(Quote).join(RFQ, RFQ.id == Quote.rfq_id).filter(Quote.id == UUID(target), RFQ.buyer_org_id == org_id).first()
        except (ValueError, TypeError):
            row = None
        if not row or row.status not in {"submitted", "under_review"}:
            raise HTTPException(404, "Open quotation not found.")
        data = {key: str(getattr(row, key)) for key in ("id", "rfq_id", "supplier_org_id", "revision", "unit_price", "currency",
                "quantity_offered", "unit", "moq_offered", "incoterm", "lead_time_days", "valid_until", "specifications", "notes")}
        return data, data
    if action == "billing_plan":
        parts = target.split(":")
        if len(parts) != 3 or parts[0] not in {"free", "pro_buyer", "pro_supplier"} or parts[1] not in {"monthly", "annual"} or parts[2] not in {"INR", "USD"}:
            raise HTTPException(422, "Invalid plan selection.")
        data = dict(zip(("plan", "interval", "currency"), parts, strict=True))
        return data, data
    if action == "billing_trial":
        if target not in {"pro_buyer", "pro_supplier"}:
            raise HTTPException(422, "Invalid trial plan.")
        return {"plan": target}, {"plan": target}
    if action == "billing_cancel":
        if target != "renewal":
            raise HTTPException(422, "Use renewal as the cancellation target.")
        sub = db.get(BillingSubscription, org_id)
        if not sub or sub.plan == "free" or sub.cancel_at_end:
            raise HTTPException(409, "No active renewal to cancel.")
        data = {"plan": sub.plan, "status": sub.status, "period_end": sub.period_end.isoformat(), "cancel_at_end": sub.cancel_at_end}
        return data, data
    raise HTTPException(422, "Unsupported approval action.")


def consume_review(db, org_id, action, target, data):
    if not rule_enabled(db, org_id, action):
        return
    digest = content_hash(data)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"workspace-review:{org_id}:{action}:{target}"})
    row = (db.query(WorkspaceApproval).filter_by(organization_id=org_id, action=action, target=target,
           digest=digest, status="approved").order_by(WorkspaceApproval.created_at.desc()).with_for_update().first())
    if not row:
        raise HTTPException(409, "This action requires a fresh workspace approval.")
    row.status = "consumed"


def request_review(db, org_id, user_id, action, target):
    data, summary = proposal(db, org_id, action, target)
    digest = content_hash(data)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"workspace-review:{org_id}:{action}:{target}"})
    old = db.query(WorkspaceApproval).filter_by(organization_id=org_id, action=action, target=target, digest=digest).filter(
        WorkspaceApproval.status.in_(["pending", "approved"])).first()
    if old:
        return old
    row = WorkspaceApproval(organization_id=org_id, requested_by=user_id, action=action, target=target,
                            digest=digest, summary=summary, status="pending", created_at=datetime.now(UTC))
    db.add(row)
    db.flush()
    return row
