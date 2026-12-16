"""Local shipment rules and provider-independent tracking event validation."""

from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.logistics import ShipmentEvent

STEPS = ("planned", "documents_prepared", "dispatched", "in_transit", "arrived", "delivered")
TRANSITIONS = {s: {STEPS[i + 1]} if i < len(STEPS) - 1 else set() for i, s in enumerate(STEPS)}
TRANSITIONS["planned"].add("cancelled")
TRANSITIONS["documents_prepared"].add("cancelled")
DOCUMENT_KINDS = (
    "commercial_invoice",
    "packing_list",
    "certificate_of_origin",
    "bill_of_lading",
    "certificate_of_analysis",
    "phytosanitary",
    "insurance",
)
GUIDANCE = [
    {"title": "APEDA rice export requirements", "url": "https://apeda.gov.in/Requirement_Export_Rice"},
    {"title": "DGFT trade policy and notices", "url": "https://www.dgft.gov.in/"},
    {
        "title": "UAE MOCCAE agricultural consignment release guidance (Arabic)",
        "url": "https://moccae.gov.ae/ar/services/release-of-agricultural-products-consignment",
    },
]


class TrackingEvent(BaseModel):
    """Normalized contract for future reviewed adapters and the local simulator."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["documents_prepared", "dispatched", "in_transit", "arrived", "delivered", "cancelled"]
    occurred_at: datetime | None = None
    note: str | None = Field(default=None, max_length=1000)
    external_id: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("occurred_at")
    @classmethod
    def timezone_required(cls, value):
        if value and value.tzinfo is None:
            raise ValueError("Include a time zone.")
        return value


class TrackingAdapter(Protocol):
    """Adapters normalize reviewed provider payloads before applying shipment rules."""

    def normalize(self, payload: dict) -> TrackingEvent: ...


class SimulatedCarrierAdapter:
    """Local fixture adapter. No network access or live carrier claims."""

    def normalize(self, payload: dict) -> TrackingEvent:
        event = TrackingEvent.model_validate(payload)
        if not event.external_id:
            raise HTTPException(422, "A simulated event identifier is required.")
        return event


def apply_tracking_event(db, shipment, event: TrackingEvent, actor_id, source="manual"):
    if source != "manual" and not event.external_id:
        raise HTTPException(422, "A provider event identifier is required.")
    if event.external_id:
        existing = (
            db.query(ShipmentEvent)
            .filter_by(shipment_id=shipment.id, source=source, external_id=event.external_id)
            .first()
        )
        if existing:
            if existing.status != event.status:
                raise HTTPException(409, "Event identifier was already used for a different status.")
            return existing, False
    if event.status not in TRANSITIONS.get(shipment.status, set()):
        raise HTTPException(409, "This shipment status transition is unavailable.")
    now = datetime.now(timezone.utc)
    at = event.occurred_at or now
    if at > now + timedelta(minutes=5):
        raise HTTPException(422, "Actual events cannot be in the future.")
    last = (
        db.query(ShipmentEvent)
        .filter(ShipmentEvent.shipment_id == shipment.id, ShipmentEvent.status.in_(STEPS[1:]))
        .order_by(ShipmentEvent.recorded_at.desc())
        .first()
    )
    if last and at < last.occurred_at:
        raise HTTPException(409, "Event precedes the latest recorded milestone.")
    shipment.status = event.status
    if event.status == "dispatched":
        shipment.actual_departure = at.date()
    if event.status == "arrived":
        shipment.actual_arrival = at.date()
    row = ShipmentEvent(
        shipment_id=shipment.id,
        status=event.status,
        source=source,
        external_id=event.external_id,
        note=event.note,
        occurred_at=at,
        actor_id=actor_id,
    )
    db.add(row)
    db.flush()
    return row, True


def default_checklist(shipment):
    return [
        {
            "kind": kind,
            "requirement": "conditional",
            "reviewed_at": None,
            "source_url": None,
            "note": "Confirm applicability with a qualified trade adviser.",
        }
        for kind in DOCUMENT_KINDS
    ]


def shipment_summary(shipment, documents, issues):
    missing = [
        item["kind"]
        for item in (shipment.checklist or default_checklist(shipment))
        if not any(d.kind == item["kind"] and d.status in {"uploaded", "reviewed"} for d in documents)
    ]
    return {
        "status": shipment.status,
        "missing_documents": missing,
        "open_issues": sum(i.status != "resolved" for i in issues),
        "limitations": "Recorded data only. Document applicability and customs clearance require qualified review.",
    }


def notify_trade(db, organization_id, kind, title, body, shipment_id):
    from app.core.database import set_rls_context
    from app.models import Membership, TradeNotificationPreference
    from app.services.notifications import notify_user
    from app.services.workspace_policy import permits

    previous = dict(db.info.get("rls_ctx") or {})
    set_rls_context(db, bypass=True)
    try:
        for member in db.query(Membership).filter_by(organization_id=organization_id).all():
            pref = db.get(TradeNotificationPreference, (organization_id, member.user_id))
            if permits(member, "order.read") and (not pref or pref.enabled):
                notify_user(
                    db,
                    user_id=member.user_id,
                    organization_id=organization_id,
                    kind=kind,
                    title=title,
                    body=body,
                    link_url="/trade-operations?shipment=" + str(shipment_id),
                )
        db.flush()
    finally:
        set_rls_context(
            db,
            user_id=previous.get("uid"),
            org_id=previous.get("oid"),
            role=previous.get("role", "anonymous"),
            bypass=previous.get("bypass") == "true",
        )


def authorized_ask_summary(db, org_id, user_id, raw_id):
    """Read only after checking the job owner's current membership. Never send this data to providers."""
    from uuid import UUID

    from sqlalchemy import or_

    from app.models import Membership, Shipment, ShipmentEvent, ShipmentIssue, TradeDocument
    from app.services.workspace_policy import permits

    try:
        shipment_id = UUID(str(raw_id))
    except (ValueError, TypeError):
        return None
    member = db.query(Membership).filter_by(organization_id=org_id, user_id=user_id).first()
    if not member or not permits(member, "order.read"):
        return None
    shipment = (
        db.query(Shipment)
        .filter(
            Shipment.id == shipment_id,
            or_(Shipment.buyer_org_id == org_id, Shipment.supplier_org_id == org_id),
        )
        .first()
    )
    if not shipment:
        return None
    events = (
        db.query(ShipmentEvent).filter_by(shipment_id=shipment.id).order_by(ShipmentEvent.recorded_at).all()
    )
    docs = (
        db.query(TradeDocument).filter_by(shipment_id=shipment.id).all()
        if permits(member, "documents.read")
        else []
    )
    issues = db.query(ShipmentIssue).filter_by(shipment_id=shipment.id, owner_org_id=org_id).all()
    summary = shipment_summary(shipment, docs, issues) if permits(member, "documents.read") else None
    lines = [
        "### Recorded shipment operations",
        f"Status: {shipment.status.replace('_', ' ')}.",
        f"Estimated arrival: {shipment.estimated_arrival or 'not recorded'}. Actual arrival: {shipment.actual_arrival or 'not recorded'}.",
        f"Open issues in your organization: {sum(i.status != 'resolved' for i in issues)}.",
    ]
    if summary:
        lines.append(
            "Checklist items without a visible upload: "
            + (", ".join(summary["missing_documents"]) or "none")
            + "."
        )
    lines.append(
        "Source: manually recorded or simulated events. Customs clearance and live tracking are unverified."
    )
    citations = [
        {
            "title": "Shipment timeline · " + e.status.replace("_", " "),
            "source_type": "trade_shipment",
            "url": f"/trade-operations?shipment={shipment.id}#timeline",
            "retrieved_at": e.recorded_at.isoformat(),
            "excerpt": e.source + " · " + e.occurred_at.isoformat(),
        }
        for e in events[-10:]
    ]
    return "\n\n".join(lines), citations
