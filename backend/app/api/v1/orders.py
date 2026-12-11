"""Agreed order records and manual shipment/document status endpoints (no live payments/escrow)."""

from __future__ import annotations

import secrets
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, or_
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.core.trade_execution import TRADE_EXECUTION_INTEGRATIONS
from app.models import RFQ, OrderRecord, Quote, ShipmentDocumentStatus
from app.schemas.trade import (
    OrderCreateFromQuote,
    OrderOut,
    OrderStatusPatch,
    ShipmentStatusCreate,
    ShipmentStatusOut,
    TradeExecutionIntegrationOut,
)
from app.services.audit import record_audit_log
from app.services.notifications import notify_organization

router = APIRouter(prefix="/orders", tags=["orders"])


def _insert_order_once(db: Session, order: OrderRecord) -> uuid.UUID | None:
    """Insert one order per quote; the unique quote constraint arbitrates races."""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        insert = postgresql_insert
    elif dialect == "sqlite":
        insert = sqlite_insert
    else:
        raise RuntimeError(f"Atomic order creation is unsupported for database dialect '{dialect}'.")

    values = {
        column.key: order.__dict__[column.key]
        for column in OrderRecord.__table__.columns
        if column.key in order.__dict__ and column.key not in {"id", "created_at", "updated_at"}
    }
    return db.execute(
        insert(OrderRecord)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[OrderRecord.quote_id])
        .returning(OrderRecord.id)
    ).scalar_one_or_none()


@router.get("/integrations", response_model=list[TradeExecutionIntegrationOut])
def list_trade_execution_integrations(
    _auth: AuthContext = Depends(get_current_auth),
) -> list[TradeExecutionIntegrationOut]:
    """Return capability readiness without exposing any execution action."""
    return [TradeExecutionIntegrationOut.model_validate(item) for item in TRADE_EXECUTION_INTEGRATIONS]


def _get_party_order(db: Session, order_id: uuid.UUID, auth: AuthContext) -> OrderRecord:
    order = db.get(OrderRecord, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if auth.role in {"admin", "moderator"}:
        return order
    if auth.org_id not in {order.buyer_org_id, order.supplier_org_id}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant order access denied.")
    return order


@router.get("", response_model=list[OrderOut])
def list_orders(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[OrderOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(OrderRecord)
    if auth.role not in {"admin", "moderator"}:
        query = query.filter(
            or_(
                OrderRecord.buyer_org_id == auth.org_id,
                OrderRecord.supplier_org_id == auth.org_id,
            )
        )
    rows = query.order_by(desc(OrderRecord.created_at)).all()
    return [OrderOut.model_validate(r) for r in rows]


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order_from_quote(
    payload: OrderCreateFromQuote,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    quote = db.get(Quote, payload.quote_id)
    if not quote:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found.")
    rfq = db.get(RFQ, quote.rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent RFQ not found.")
    if rfq.buyer_org_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only buyer RFQ owner can finalize order.")
    if quote.status != "accepted":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Quote must be accepted before creating order.")

    total = (Decimal(quote.unit_price_usd) * Decimal(quote.quantity_offered)).quantize(Decimal("0.01"))
    new_order = OrderRecord(
        order_number=f"AGV-{secrets.token_hex(4).upper()}",
        rfq_id=rfq.id,
        quote_id=quote.id,
        buyer_org_id=rfq.buyer_org_id,
        supplier_org_id=quote.supplier_org_id,
        product_title=rfq.title,
        category_slug=rfq.category_slug,
        quantity=quote.quantity_offered,
        unit=quote.unit,
        agreed_unit_price_usd=quote.unit_price_usd,
        agreed_total_usd=total,
        incoterm=quote.incoterm,
        payment_terms_note=payload.payment_terms_note,
        status="agreed",
        is_live_payment_enabled=False,
        is_demo=rfq.is_demo or quote.is_demo,
    )
    order_id = _insert_order_once(db, new_order)
    if order_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order already exists for this quote.")
    order = db.get(OrderRecord, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Created order could not be loaded.")

    notify_organization(
        db,
        organization_id=quote.supplier_org_id,
        kind="order_agreed",
        title=f"Order record {order.order_number} created",
        body="Buyer created the agreed trade order record. Proceed to manual export document milestones.",
        link_url=f"/orders/{order.id}",
    )
    record_audit_log(
        db,
        action="order.created",
        resource_type="order_record",
        resource_id=str(order.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"order_number": order.order_number},
    )
    db.commit()
    db.refresh(order)
    return OrderOut.model_validate(order)


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)
    return OrderOut.model_validate(order)


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)
    if auth.role == "moderator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Moderators have read-only order access.")
    try:
        apply_state_transition(
            db,
            order,
            "status",
            payload.status,
            workflow="order",
            actor_role=auth.role,
            resource_type="order_record",
            resource_id=order.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            request=request,
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit_log(
        db,
        action="order.status_updated",
        resource_type="order_record",
        resource_id=str(order.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": payload.status},
    )
    db.commit()
    db.refresh(order)
    return OrderOut.model_validate(order)


@router.post("/{order_id}/shipments", response_model=ShipmentStatusOut, status_code=status.HTTP_201_CREATED)
def add_shipment_or_document_status(
    order_id: uuid.UUID,
    payload: ShipmentStatusCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ShipmentStatusOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)
    if auth.role == "moderator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Moderators have read-only shipment access.")

    item = ShipmentDocumentStatus(
        order_id=order.id,
        record_type=payload.record_type,
        doc_or_milestone_name=payload.doc_or_milestone_name.strip(),
        status="pending",
        reference_note=payload.reference_note,
        file_id=payload.file_id,
        updated_by_user_id=auth.user_id,
    )
    db.add(item)
    db.flush()
    try:
        apply_state_transition(
            db,
            item,
            "status",
            payload.status,
            workflow="shipment_document",
            actor_role=auth.role,
            resource_type="shipment_document_status",
            resource_id=item.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            request=request,
            metadata={"order_id": str(order.id), "milestone": payload.doc_or_milestone_name},
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit_log(
        db,
        action="order.shipment_milestone_added",
        resource_type="shipment_document_status",
        resource_id=str(order.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"milestone": payload.doc_or_milestone_name, "status": payload.status},
    )
    db.commit()
    db.refresh(item)
    return ShipmentStatusOut.model_validate(item)
