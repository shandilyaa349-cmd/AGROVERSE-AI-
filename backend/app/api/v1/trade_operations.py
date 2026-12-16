"""Private, manual trade operations for the two parties to an agreed order."""

import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, or_, text

from app.api.v1.orders import upload_order_trade_document
from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import (
    Membership,
    OrderRecord,
    Shipment,
    ShipmentCost,
    ShipmentEvent,
    ShipmentIssue,
    StoredFile,
    TradeChecklistTemplate,
    TradeDocument,
    TradeNotificationPreference,
)
from app.services.audit import record_audit_log
from app.services.marketplace_quality import normalize_country
from app.services.storage import create_presigned_download_url_async, get_storage, read_private_bytes_async
from app.services.trade_operations import (
    DOCUMENT_KINDS,
    GUIDANCE,
    SimulatedCarrierAdapter,
    TrackingEvent,
    apply_tracking_event,
    default_checklist,
    notify_trade,
    shipment_summary,
)
from app.services.workspace_policy import permits, require

router = APIRouter(prefix="/trade-operations", tags=["trade operations"])
DocKind = Literal[
    "commercial_invoice",
    "packing_list",
    "certificate_of_origin",
    "bill_of_lading",
    "certificate_of_analysis",
    "phytosanitary",
    "insurance",
]
Status = Literal["open", "in_progress", "resolved"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ShipmentInput(Input):
    order_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    origin: str = Field(min_length=2, max_length=80)
    destination: str = Field(min_length=2, max_length=80)
    transport_mode: Literal["sea", "air", "road", "rail", "multimodal", "other"]
    carrier: str | None = Field(default=None, max_length=160)
    reference: str | None = Field(default=None, max_length=100)
    incoterms_edition: Literal["2020", "2010", "2000"] | None = None
    named_place: str | None = Field(default=None, max_length=160)
    estimated_departure: date | None = None
    estimated_arrival: date | None = None

    @field_validator("origin", "destination")
    @classmethod
    def country(cls, value):
        return normalize_country(value)

    @model_validator(mode="after")
    def dates(self):
        if (
            self.estimated_departure
            and self.estimated_arrival
            and self.estimated_arrival < self.estimated_departure
        ):
            raise ValueError("Arrival must follow departure.")
        return self


class CostInput(Input):
    kind: Literal["freight", "insurance", "handling", "other"]
    amount: Decimal = Field(ge=0, max_digits=16, decimal_places=4)
    currency: Literal["INR", "USD", "AED", "EUR", "GBP"]
    unit: str | None = Field(default=None, max_length=30)
    basis: Literal["estimated", "actual"]


class IssueInput(Input):
    kind: Literal["delay", "missing_document", "quantity", "other"]
    description: str = Field(min_length=3, max_length=1000)
    due_date: date | None = None
    assignee_id: UUID | None = None


class IssueUpdate(Input):
    status: Status
    resolution: str | None = Field(default=None, max_length=1000)


class ReviewInput(Input):
    status: Literal["reviewed", "rejected"]
    note: str = Field(min_length=3, max_length=1000)


class ShareInput(Input):
    confirmed: bool


class ChecklistItem(Input):
    kind: DocKind
    requirement: Literal["required", "conditional", "optional"]
    source_url: str | None = Field(default=None, max_length=500)
    reviewed_at: date | None = None
    note: str = Field(default="Confirm applicability with a qualified trade adviser.", max_length=500)

    @field_validator("source_url")
    @classmethod
    def official_source(cls, value):
        if value:
            url = urlsplit(value)
            host = (url.hostname or "").lower()
            if (
                url.scheme != "https"
                or url.username
                or url.password
                or not (
                    host.endswith(".gov.in")
                    or host.endswith(".gov.ae")
                    or re.search(r"\.(?:gov|gouv|govt)(?:\.[a-z]{2})?$", host)
                    or host in {"u.ae", "dgft.gov.in", "apeda.gov.in"}
                )
            ):
                raise ValueError("Use an official HTTPS government source.")
        return value


def scope(auth, db, permission="order.read"):
    require(auth.membership, permission)
    if permission == "order.documents.write" and auth.role == "moderator":
        raise HTTPException(403, "Moderators have read-only shipment access.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def order_for(db, auth, order_id, lock=False):
    q = db.query(OrderRecord).filter(
        OrderRecord.id == order_id,
        or_(OrderRecord.buyer_org_id == auth.org_id, OrderRecord.supplier_org_id == auth.org_id),
    )
    row = (q.with_for_update().populate_existing() if lock else q).first()
    if not row:
        raise HTTPException(404, "Order not found.")
    return row


def shipment_for(db, auth, shipment_id, lock=False):
    q = db.query(Shipment).filter(
        Shipment.id == shipment_id,
        or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id),
    )
    row = (q.with_for_update().populate_existing() if lock else q).first()
    if not row:
        raise HTTPException(404, "Shipment not found.")
    order_for(db, auth, row.order_id)
    return row


def serialize(row):
    return {
        col.key: str(value) if isinstance(value := getattr(row, col.key), (UUID, Decimal)) else value
        for col in row.__table__.columns
    }


def serialize_shipments(db, rows):
    order_ids = {row.order_id for row in rows}
    demos = (
        dict(db.query(OrderRecord.id, OrderRecord.is_demo).filter(OrderRecord.id.in_(order_ids)).all())
        if order_ids
        else {}
    )
    return [{**serialize(row), "is_demo": demos.get(row.order_id, False)} for row in rows]


def audit(db, auth, request, action, row_id):
    record_audit_log(
        db,
        action="trade_operations." + action,
        resource_type="trade_shipment",
        resource_id=str(row_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )


def notify(db, shipment, kind, message):
    for org in (shipment.buyer_org_id, shipment.supplier_org_id):
        notify_trade(db, org, kind, "Trade operations update", message, shipment.id)


class NotificationPreferenceInput(Input):
    enabled: bool


@router.get("/notification-preference")
def get_notification_preference(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(auth, db)
    row = db.get(TradeNotificationPreference, (auth.org_id, auth.user_id))
    return {"enabled": row.enabled if row else True}


@router.put("/notification-preference")
def set_notification_preference(
    payload: NotificationPreferenceInput,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db)
    row = db.get(TradeNotificationPreference, (auth.org_id, auth.user_id))
    if not row:
        row = TradeNotificationPreference(organization_id=auth.org_id, user_id=auth.user_id)
        db.add(row)
    row.enabled = payload.enabled
    db.commit()
    return {"enabled": row.enabled}


def detail(db, auth, row):
    is_demo = order_for(db, auth, row.order_id).is_demo
    docs = (
        db.query(TradeDocument).filter_by(shipment_id=row.id).order_by(TradeDocument.version.desc()).all()
        if permits(auth.membership, "documents.read")
        else []
    )
    issues = db.query(ShipmentIssue).filter_by(shipment_id=row.id, owner_org_id=auth.org_id).all()
    costs = db.query(ShipmentCost).filter_by(shipment_id=row.id, owner_org_id=auth.org_id).all()
    events = db.query(ShipmentEvent).filter_by(shipment_id=row.id).order_by(ShipmentEvent.recorded_at).all()
    return {
        **serialize(row),
        "is_demo": is_demo,
        "simulation_enabled": get_settings().APP_ENV.lower() in {"development", "test"} and is_demo,
        "events": [serialize(e) for e in events],
        "documents": [serialize(d) for d in docs],
        "issues": [serialize(i) for i in issues],
        "costs": [serialize(c) for c in costs],
        "checklist": row.checklist or default_checklist(row),
        "guidance": GUIDANCE if row.origin == "IN" and row.commodity.lower().find("rice") >= 0 else [],
        "summary": shipment_summary(row, docs, issues)
        if permits(auth.membership, "documents.read")
        else None,
        "documents_visible": permits(auth.membership, "documents.read"),
    }


@router.get("/overview")
def overview(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(auth, db)
    today = datetime.now(timezone.utc).date()
    parties = or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id)
    delivered = db.query(Shipment).filter(
        parties,
        Shipment.status == "delivered",
        Shipment.actual_arrival.isnot(None),
        Shipment.estimated_arrival.isnot(None),
    )
    costs = (
        db.query(ShipmentCost.basis, ShipmentCost.currency, func.sum(ShipmentCost.amount))
        .join(Shipment, Shipment.id == ShipmentCost.shipment_id)
        .filter(parties, ShipmentCost.owner_org_id == auth.org_id)
        .group_by(ShipmentCost.basis, ShipmentCost.currency)
        .all()
    )
    active = db.query(Shipment).filter(parties, Shipment.status.notin_(("delivered", "cancelled")))
    upcoming = (
        active.filter(Shipment.estimated_arrival >= today).order_by(Shipment.estimated_arrival).limit(5).all()
    )
    recent = (
        db.query(ShipmentEvent)
        .join(Shipment, Shipment.id == ShipmentEvent.shipment_id)
        .filter(parties)
        .order_by(ShipmentEvent.recorded_at.desc())
        .limit(5)
        .all()
    )
    pending = None
    if permits(auth.membership, "documents.read"):
        # Only explicitly required checklist entries count. Conditional items need human review.
        pending = db.execute(
            text("""
            SELECT count(*) FROM trade_shipments s
            CROSS JOIN LATERAL jsonb_array_elements(s.checklist) item
            WHERE (s.buyer_org_id = :org OR s.supplier_org_id = :org)
              AND s.status NOT IN ('delivered', 'cancelled') AND item->>'requirement' = 'required'
              AND NOT EXISTS (SELECT 1 FROM trade_operation_documents d WHERE d.shipment_id = s.id
                  AND d.kind = item->>'kind' AND d.status IN ('uploaded', 'reviewed'))
        """),
            {"org": auth.org_id},
        ).scalar_one()
    return {
        "active": active.count(),
        "overdue": active.filter(Shipment.estimated_arrival < today, Shipment.status != "arrived").count(),
        "pending_required_documents": pending,
        "delivery_performance": {
            "with_both_dates": delivered.count(),
            "arrived_by_estimate": delivered.filter(
                Shipment.actual_arrival <= Shipment.estimated_arrival
            ).count(),
        },
        "own_cost_totals": [
            {"basis": basis, "currency": currency, "amount": str(amount)} for basis, currency, amount in costs
        ],
        "upcoming": serialize_shipments(db, upcoming),
        "recent": [serialize(e) for e in recent],
        "checked_at": datetime.now(timezone.utc),
    }


@router.get("/shipments")
def list_shipments(
    commodity: str | None = Query(None, max_length=100),
    country: str | None = Query(None, max_length=80),
    status: str | None = Query(None, max_length=30),
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db)
    q = db.query(Shipment).filter(
        or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id)
    )
    if commodity:
        q = q.filter(
            Shipment.commodity.ilike(
                "%" + commodity.replace("%", r"\%").replace("_", r"\_") + "%", escape="\\"
            )
        )
    if country:
        try:
            code = normalize_country(country)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        q = q.filter(or_(Shipment.origin == code, Shipment.destination == code))
    if status:
        q = q.filter(Shipment.status == status)
    total = q.count()
    rows = (
        q.order_by(Shipment.estimated_arrival.asc().nullslast(), Shipment.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    today = datetime.now(timezone.utc).date()
    return {
        "total": total,
        "items": [
            {
                **data,
                "overdue": bool(
                    r.estimated_arrival
                    and r.estimated_arrival < today
                    and r.status not in {"arrived", "delivered", "cancelled"}
                ),
            }
            for r, data in zip(rows, serialize_shipments(db, rows), strict=True)
        ],
    }


@router.post("/shipments", status_code=201)
def create_shipment(
    payload: ShipmentInput,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    order = order_for(db, auth, payload.order_id, lock=True)
    if order.status in {"cancelled", "delivered"}:
        raise HTTPException(409, "This order cannot receive new shipments.")
    allocated = sum(
        (
            r.quantity
            for r in db.query(Shipment)
            .filter_by(order_id=order.id)
            .filter(Shipment.status != "cancelled")
            .all()
        ),
        Decimal(0),
    )
    if allocated + payload.quantity > order.quantity:
        raise HTTPException(409, "Shipment quantities exceed the agreed order quantity.")
    row = Shipment(
        **payload.model_dump(),
        buyer_org_id=order.buyer_org_id,
        supplier_org_id=order.supplier_org_id,
        commodity=order.product_title,
        unit=order.unit,
        incoterm=order.incoterm,
        created_by=auth.user_id,
    )
    template = db.get(
        TradeChecklistTemplate, (auth.org_id, payload.origin, payload.destination, order.category_slug)
    )
    if template:
        row.checklist = template.checklist
    db.add(row)
    db.flush()
    db.add(
        ShipmentEvent(
            shipment_id=row.id,
            status="planned",
            source="manual",
            actor_id=auth.user_id,
            occurred_at=datetime.now(timezone.utc),
        )
    )
    audit(db, auth, request, "created", row.id)
    notify(db, row, "shipment_planned", "A shipment was planned for an agreed order.")
    db.commit()
    return detail(db, auth, row)


@router.get("/shipments/{shipment_id}")
def get_shipment(shipment_id: UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(auth, db)
    return detail(db, auth, shipment_for(db, auth, shipment_id))


@router.post("/shipments/{shipment_id}/events")
def add_event(
    shipment_id: UUID,
    payload: TrackingEvent,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    row = shipment_for(db, auth, shipment_id, lock=True)
    event, changed = apply_tracking_event(db, row, payload, auth.user_id)
    if changed:
        audit(db, auth, request, "milestone", row.id)
        notify(db, row, "shipment_milestone", "A manual shipment milestone was recorded.")
    db.commit()
    return serialize(event)


@router.post("/shipments/{shipment_id}/simulated-events")
def simulated_event(
    shipment_id: UUID,
    payload: TrackingEvent,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    if get_settings().APP_ENV.lower() not in {"development", "test"}:
        raise HTTPException(404, "Simulator unavailable.")
    scope(auth, db, "order.documents.write")
    row = shipment_for(db, auth, shipment_id, lock=True)
    if not order_for(db, auth, row.order_id).is_demo:
        raise HTTPException(403, "Simulation requires a demo order.")
    normalized = SimulatedCarrierAdapter().normalize(payload.model_dump())
    event, changed = apply_tracking_event(db, row, normalized, auth.user_id, source="simulated")
    if changed:
        audit(db, auth, request, "simulated_event", row.id)
        notify(db, row, "shipment_simulated", "A simulated shipment event was recorded.")
    db.commit()
    return serialize(event)


@router.put("/shipments/{shipment_id}/checklist")
def update_checklist(
    shipment_id: UUID,
    payload: list[ChecklistItem],
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    row = shipment_for(db, auth, shipment_id, lock=True)
    if not payload or len(payload) > len(DOCUMENT_KINDS) or len({p.kind for p in payload}) != len(payload):
        raise HTTPException(422, "Provide unique document checklist items.")
    row.checklist = [p.model_dump(mode="json") for p in payload]
    row.missing_docs_alerted = False
    audit(db, auth, request, "checklist_updated", row.id)
    db.commit()
    return row.checklist


@router.put("/shipments/{shipment_id}/checklist-template")
def save_checklist_template(
    shipment_id: UUID, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)
):
    from sqlalchemy.dialects.postgresql import insert

    scope(auth, db, "order.documents.write")
    row = shipment_for(db, auth, shipment_id, lock=True)
    order = order_for(db, auth, row.order_id)
    checklist = row.checklist or default_checklist(row)
    stmt = insert(TradeChecklistTemplate).values(
        organization_id=auth.org_id,
        origin=row.origin,
        destination=row.destination,
        category_slug=order.category_slug,
        checklist=checklist,
        updated_by=auth.user_id,
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["organization_id", "origin", "destination", "category_slug"],
            set_={
                "checklist": checklist,
                "updated_by": auth.user_id,
                "updated_at": datetime.now(timezone.utc),
            },
        )
    )
    audit(db, auth, request, "checklist_template_saved", row.id)
    db.commit()
    return {"saved": True}


@router.post("/shipments/{shipment_id}/documents", status_code=201)
async def upload_document(
    shipment_id: UUID,
    request: Request,
    kind: DocKind = Form(...),
    shared: bool = Form(False),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    shipment = shipment_for(db, auth, shipment_id)
    uploaded = await upload_order_trade_document(shipment.order_id, request, file, auth, db)
    scope(auth, db, "order.documents.write")
    shipment = shipment_for(db, auth, shipment_id, lock=True)
    version = (
        max(
            (
                d.version
                for d in db.query(TradeDocument)
                .filter_by(shipment_id=shipment.id, kind=kind, owner_org_id=auth.org_id)
                .all()
            ),
            default=0,
        )
        + 1
    )
    # Private versions belonging to the other party are invisible under RLS. Use a per-owner version sequence.
    doc = TradeDocument(
        shipment_id=shipment.id,
        file_id=uploaded.file_id,
        owner_org_id=auth.org_id,
        kind=kind,
        version=version,
        shared=shared,
        status="uploaded",
    )
    db.add(doc)
    db.flush()
    audit(db, auth, request, "document_uploaded", shipment.id)
    if shared:
        notify(db, shipment, "shipment_document", "A trade document was shared for review.")
    db.commit()
    return serialize(doc)


@router.post("/shipments/{shipment_id}/documents/{document_id}/review")
def review_document(
    shipment_id: UUID,
    document_id: UUID,
    payload: ReviewInput,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    require(auth.membership, "documents.read")
    shipment = shipment_for(db, auth, shipment_id, lock=True)
    doc = db.query(TradeDocument).filter_by(id=document_id, shipment_id=shipment.id).with_for_update().first()
    if not doc or not doc.shared or doc.owner_org_id == auth.org_id:
        raise HTTPException(404, "Shared document not found.")
    if doc.status != "uploaded":
        raise HTTPException(
            409, "This document has already been reviewed. Upload a new version for another review."
        )
    doc.status, doc.review_note, doc.reviewed_by = payload.status, payload.note, auth.user_id
    audit(db, auth, request, "document_reviewed", shipment.id)
    notify(db, shipment, "shipment_document", "A shared trade document was reviewed.")
    db.commit()
    return serialize(doc)


@router.post("/shipments/{shipment_id}/documents/{document_id}/share")
def share_document(
    shipment_id: UUID,
    document_id: UUID,
    payload: ShareInput,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    require(auth.membership, "documents.read")
    shipment = shipment_for(db, auth, shipment_id, lock=True)
    doc = (
        db.query(TradeDocument)
        .filter_by(id=document_id, shipment_id=shipment.id, owner_org_id=auth.org_id)
        .first()
    )
    if not doc:
        raise HTTPException(404, "Document not found.")
    if not payload.confirmed:
        raise HTTPException(422, "Confirm sharing with the order counterparty.")
    if not doc.shared:
        doc.shared = True
        audit(db, auth, request, "document_shared", shipment.id)
        notify(db, shipment, "shipment_document", "A trade document was shared for review.")
        db.commit()
    return serialize(doc)


@router.get("/shipments/{shipment_id}/documents/{document_id}/download")
async def download_document(
    shipment_id: UUID,
    document_id: UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db)
    require(auth.membership, "documents.read")
    shipment = shipment_for(db, auth, shipment_id)
    doc = db.query(TradeDocument).filter_by(id=document_id, shipment_id=shipment.id).first()
    if not doc or (doc.owner_org_id != auth.org_id and not doc.shared):
        raise HTTPException(404, "Document not found.")
    set_rls_context(db, bypass=True)
    try:
        file = db.get(StoredFile, doc.file_id)
    finally:
        scope(auth, db)
    if (
        not file
        or file.organization_id != doc.owner_org_id
        or file.purpose != "trade_document"
        or file.quarantine_status != "clean"
    ):
        raise HTTPException(403, "Document is unavailable or quarantined.")
    storage = get_storage()
    url = await create_presigned_download_url_async(
        storage, storage_key=file.storage_key, expires_seconds=get_settings().DOWNLOAD_TOKEN_EXPIRE_SECONDS
    )
    audit(db, auth, request, "document_downloaded", shipment.id)
    db.commit()
    if url:
        return RedirectResponse(url, status_code=307)
    data = await read_private_bytes_async(storage, file.storage_key)
    from urllib.parse import quote

    return Response(
        data,
        media_type=file.content_type,
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(file.original_filename),
            "Cache-Control": "no-store",
        },
    )


@router.post("/shipments/{shipment_id}/costs", status_code=201)
def add_cost(
    shipment_id: UUID,
    payload: CostInput,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    shipment = shipment_for(db, auth, shipment_id)
    row = ShipmentCost(
        shipment_id=shipment.id, owner_org_id=auth.org_id, actor_id=auth.user_id, **payload.model_dump()
    )
    db.add(row)
    db.flush()
    audit(db, auth, request, "cost_recorded", shipment.id)
    db.commit()
    return serialize(row)


@router.post("/shipments/{shipment_id}/issues", status_code=201)
def add_issue(
    shipment_id: UUID,
    payload: IssueInput,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    shipment = shipment_for(db, auth, shipment_id, lock=True)
    if (
        payload.assignee_id
        and not db.query(Membership)
        .filter_by(organization_id=auth.org_id, user_id=payload.assignee_id)
        .first()
    ):
        raise HTTPException(422, "Assignee must belong to your organization.")
    history = [
        {"status": "open", "at": datetime.now(timezone.utc).isoformat(), "actor_id": str(auth.user_id)}
    ]
    row = ShipmentIssue(
        shipment_id=shipment.id,
        owner_org_id=auth.org_id,
        status="open",
        history=history,
        **payload.model_dump(),
    )
    db.add(row)
    db.add(
        ShipmentEvent(
            shipment_id=shipment.id,
            status="exception_reported",
            source="manual",
            actor_id=auth.user_id,
            occurred_at=datetime.now(timezone.utc),
            note="An exception was reported for internal review.",
        )
    )
    audit(db, auth, request, "issue_opened", shipment.id)
    # Issue details and assignee remain private to the recording organization.
    db.flush()
    db.commit()
    return serialize(row)


@router.patch("/shipments/{shipment_id}/issues/{issue_id}")
def update_issue(
    shipment_id: UUID,
    issue_id: UUID,
    payload: IssueUpdate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    scope(auth, db, "order.documents.write")
    shipment_for(db, auth, shipment_id, lock=True)
    row = (
        db.query(ShipmentIssue)
        .filter_by(id=issue_id, shipment_id=shipment_id, owner_org_id=auth.org_id)
        .first()
    )
    if not row:
        raise HTTPException(404, "Issue not found.")
    allowed = {"open": {"in_progress", "resolved"}, "in_progress": {"resolved"}, "resolved": set()}
    if payload.status not in allowed.get(row.status, set()):
        raise HTTPException(409, "Invalid issue status transition.")
    if payload.status == "resolved" and not payload.resolution:
        raise HTTPException(422, "Add resolution notes.")
    row.status, row.resolution = payload.status, payload.resolution
    row.history = [
        *(row.history or []),
        {"status": row.status, "at": datetime.now(timezone.utc).isoformat(), "actor_id": str(auth.user_id)},
    ]
    audit(db, auth, request, "issue_updated", shipment_id)
    db.commit()
    return serialize(row)


@router.get("/shipments/{shipment_id}/assistant")
def assistant(shipment_id: UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(auth, db)
    shipment = shipment_for(db, auth, shipment_id)
    data = detail(db, auth, shipment)
    summary = data["summary"]
    findings = ["Recorded shipment status: " + shipment.status.replace("_", " ") + "."]
    if summary:
        findings.append(
            "Checklist items without an uploaded or reviewed document: "
            + (", ".join(summary["missing_documents"]) or "none")
            + ". Applicability needs review."
        )
    findings.append(
        f"Open issues recorded by your organization: {sum(i['status'] != 'resolved' for i in data['issues'])}."
    )
    citations = [
        {
            "label": e["status"],
            "at": e["occurred_at"],
            "source": e["source"],
            "url": f"/trade-operations?shipment={shipment.id}#timeline",
        }
        for e in data["events"]
    ]
    return {
        "findings": findings,
        "citations": citations,
        "limitations": "Summary of recorded data only. No live carrier or customs verification.",
        "shipment_id": shipment.id,
    }


@router.get("/report")
def report(
    start: date | None = None,
    end: date | None = None,
    commodity: str | None = Query(None, max_length=100),
    country: str | None = Query(None, max_length=80),
    status: str | None = Query(None, max_length=30),
    auth: AuthContext = Depends(get_current_auth),
    db=Depends(get_rls_db),
):
    import csv
    import io

    scope(auth, db)
    if start and end and start > end:
        raise HTTPException(422, "Start date must precede end date.")
    q = db.query(Shipment).filter(
        or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id)
    )
    if start:
        q = q.filter(Shipment.created_at >= datetime.combine(start, datetime.min.time(), timezone.utc))
    if end:
        q = q.filter(Shipment.created_at <= datetime.combine(end, datetime.max.time(), timezone.utc))
    if commodity:
        q = q.filter(Shipment.commodity.icontains(commodity, autoescape=True))
    if country:
        try:
            code = normalize_country(country)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        q = q.filter(or_(Shipment.origin == code, Shipment.destination == code))
    if status:
        q = q.filter(Shipment.status == status)
    rows = q.order_by(Shipment.created_at.desc()).limit(5001).all()
    if len(rows) > 5000:
        raise HTTPException(422, "Narrow the report date range.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "shipment_id",
            "order_id",
            "commodity",
            "quantity",
            "unit",
            "origin",
            "destination",
            "status_manual_or_simulated",
            "estimated_arrival",
            "actual_arrival",
            "visible_documents",
            "reviewed_documents",
            "own_costs_by_currency",
            "source",
        ]
    )

    def safe(value):
        text = str(value or "")
        return "'" + text if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")) else text

    from collections import defaultdict

    docs_by_shipment, costs_by_shipment = defaultdict(list), defaultdict(list)
    ids = [r.id for r in rows]
    if ids:
        if permits(auth.membership, "documents.read"):
            for doc in db.query(TradeDocument).filter(TradeDocument.shipment_id.in_(ids)).all():
                docs_by_shipment[doc.shipment_id].append(doc)
        for cost in (
            db.query(ShipmentCost)
            .filter(ShipmentCost.shipment_id.in_(ids), ShipmentCost.owner_org_id == auth.org_id)
            .all()
        ):
            costs_by_shipment[cost.shipment_id].append(cost)
    for row in rows:
        docs, costs = docs_by_shipment[row.id], costs_by_shipment[row.id]
        writer.writerow(
            [
                row.id,
                row.order_id,
                safe(row.commodity),
                row.quantity,
                safe(row.unit),
                row.origin,
                row.destination,
                row.status,
                row.estimated_arrival,
                row.actual_arrival,
                len(docs),
                sum(d.status == "reviewed" for d in docs),
                safe("; ".join(f"{c.basis} {c.kind} {c.amount} {c.currency}" for c in costs)),
                "manual or simulated records",
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="trade-operations.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/integrations")
def integrations(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(auth, db)
    last = (
        db.query(ShipmentEvent.recorded_at)
        .join(Shipment, Shipment.id == ShipmentEvent.shipment_id)
        .filter(
            or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id),
            ShipmentEvent.source == "simulated",
        )
        .order_by(ShipmentEvent.recorded_at.desc())
        .first()
    )
    return {
        "carrier": {
            "status": "not_connected",
            "last_checked_at": None,
            "live_enabled": False,
            "last_simulated_event_at": last[0] if last else None,
            "description": "Manual records and local demo simulation only.",
        }
    }
