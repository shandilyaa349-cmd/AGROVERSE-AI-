"""Agreed order records and manual shipment/document status endpoints (no live payments/escrow)."""

from __future__ import annotations

import secrets
import uuid
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import desc, or_
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.api.v1.verification import _read_upload_with_limit
from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.core.trade_execution import TRADE_EXECUTION_INTEGRATIONS
from app.models import (
    RFQ,
    AuditLog,
    Company,
    OrderRecord,
    Organization,
    OrgQuota,
    Quote,
    ShipmentDocumentStatus,
    StoredFile,
)
from app.schemas.trade import (
    OrderCreateFromQuote,
    OrderOut,
    OrderStatusPatch,
    ShipmentStatusCreate,
    ShipmentStatusOut,
    ShipmentStatusPatch,
    TradeDocumentUploadOut,
    TradeExecutionIntegrationOut,
)
from app.security.authorization import (
    assert_stored_file_allowed_for_parties,
    assert_stored_file_attachable,
)
from app.services.audit import record_audit_log
from app.services.billing import guard_storage
from app.services.notifications import notify_organization
from app.services.storage import (
    create_presigned_download_url_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)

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


def _build_shipment_outs(
    db: Session,
    items: list[ShipmentDocumentStatus],
    auth: AuthContext,
) -> list[ShipmentStatusOut]:
    if not items:
        return []
    file_ids = list({i.file_id for i in items if i.file_id is not None})
    filenames: dict[uuid.UUID, str] = {}
    if file_ids:
        set_rls_context(db, bypass=True)
        try:
            for fid, fname in (
                db.query(StoredFile.id, StoredFile.original_filename)
                .filter(StoredFile.id.in_(file_ids))
                .all()
            ):
                filenames[fid] = fname
        finally:
            set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    return [
        ShipmentStatusOut(
            id=i.id,
            order_id=i.order_id,
            record_type=i.record_type,
            doc_or_milestone_name=i.doc_or_milestone_name,
            status=i.status,
            reference_note=i.reference_note,
            file_id=i.file_id,
            attachment_filename=filenames.get(i.file_id) if i.file_id else None,
            updated_by_user_id=i.updated_by_user_id,
            created_at=i.created_at,
        )
        for i in items
    ]


def _build_order_outs(
    db: Session,
    orders: list[OrderRecord],
    auth: AuthContext,
) -> list[OrderOut]:
    if not orders:
        return []
    org_ids = list({o.buyer_org_id for o in orders} | {o.supplier_org_id for o in orders})
    rfq_ids = list({o.rfq_id for o in orders if o.rfq_id is not None})
    all_shipments = [s for o in orders for s in (o.shipment_statuses or [])]
    file_ids = list({s.file_id for s in all_shipments if s.file_id is not None})

    company_names: dict[uuid.UUID, str] = {}
    histories: dict[str, list[dict]] = {}
    rfq_meta: dict[uuid.UUID, tuple[str, Optional[str], str]] = {}
    file_meta: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}

    set_rls_context(db, bypass=True)
    try:
        for entry in db.query(AuditLog).filter(
            AuditLog.resource_type == "order_record", AuditLog.resource_id.in_([str(o.id) for o in orders]),
            AuditLog.action == "state_transition",
        ).order_by(AuditLog.created_at.asc()).all():
            histories.setdefault(entry.resource_id, []).append({
                "status": entry.metadata_json.get("new_state"), "at": entry.created_at.isoformat(),
            })
        for oid, cname in (
            db.query(Company.organization_id, Company.display_name)
            .filter(Company.organization_id.in_(org_ids))
            .all()
        ):
            company_names[oid] = cname
        missing_orgs = [oid for oid in org_ids if oid not in company_names]
        if missing_orgs:
            for oid, oname in (
                db.query(Organization.id, Organization.name)
                .filter(Organization.id.in_(missing_orgs))
                .all()
            ):
                company_names[oid] = oname
        if rfq_ids:
            for rid, title, hs, dest in (
                db.query(RFQ.id, RFQ.title, RFQ.hs_code, RFQ.destination_country)
                .filter(RFQ.id.in_(rfq_ids))
                .all()
            ):
                rfq_meta[rid] = (title, hs, dest)
        if file_ids:
            for fid, f_org_id, fname in (
                db.query(StoredFile.id, StoredFile.organization_id, StoredFile.original_filename)
                .filter(StoredFile.id.in_(file_ids))
                .all()
            ):
                file_meta[fid] = (f_org_id, fname)
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    out: list[OrderOut] = []
    for o in orders:
        rtitle, rhs, rdest = rfq_meta.get(o.rfq_id, (None, None, None)) if o.rfq_id else (None, None, None)
        order_parties = {o.buyer_org_id, o.supplier_org_id}
        shipments_out = [
            ShipmentStatusOut(
                id=s.id,
                order_id=s.order_id,
                record_type=s.record_type,
                doc_or_milestone_name=s.doc_or_milestone_name,
                status=s.status,
                reference_note=s.reference_note,
                file_id=s.file_id,
                attachment_filename=(
                    file_meta[s.file_id][1]
                    if s.file_id and s.file_id in file_meta and file_meta[s.file_id][0] in order_parties
                    else None
                ),
                updated_by_user_id=s.updated_by_user_id,
                created_at=s.created_at,
            )
            for s in (o.shipment_statuses or [])
        ]
        out.append(
            OrderOut(
                id=o.id,
                order_number=o.order_number,
                rfq_id=o.rfq_id,
                quote_id=o.quote_id,
                buyer_org_id=o.buyer_org_id,
                supplier_org_id=o.supplier_org_id,
                buyer_company_name=company_names.get(o.buyer_org_id),
                supplier_company_name=company_names.get(o.supplier_org_id),
                rfq_title=rtitle,
                hs_code=rhs,
                destination_country=rdest,
                product_title=o.product_title,
                category_slug=o.category_slug,
                quantity=o.quantity,
                unit=o.unit,
                agreed_unit_price_usd=o.agreed_unit_price_usd,
                agreed_total_usd=o.agreed_total_usd,
                agreed_unit_price=o.agreed_unit_price,
                agreed_total=o.agreed_total,
                currency=o.currency,
                incoterm=o.incoterm,
                payment_terms_note=o.payment_terms_note,
                status=o.status,
                is_live_payment_enabled=o.is_live_payment_enabled,
                is_demo=o.is_demo,
                created_at=o.created_at,
                shipment_statuses=shipments_out,
                status_history=histories.get(str(o.id), []),
            )
        )
    return out


def _get_party_order(db: Session, order_id: uuid.UUID, auth: AuthContext, *, lock: bool = False) -> OrderRecord:
    order = (db.query(OrderRecord).filter(OrderRecord.id == order_id).with_for_update().populate_existing().first()
             if lock else db.get(OrderRecord, order_id))
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if auth.role in {"admin", "moderator"}:
        return order
    if auth.org_id not in {order.buyer_org_id, order.supplier_org_id}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant order access denied.")
    return order


def _notify_order_counterparty(db: Session, order: OrderRecord, auth: AuthContext, kind: str, body: str) -> None:
    recipient = order.supplier_org_id if auth.org_id == order.buyer_org_id else order.buyer_org_id
    notify_organization(db, organization_id=recipient, kind=kind, title=f"Order {order.order_number} updated",
                        body=body, link_url=f"/orders/{order.id}")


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
    return _build_order_outs(db, rows, auth)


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

    total = (Decimal(quote.unit_price) * Decimal(quote.quantity_offered)).quantize(Decimal("0.01"))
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
        agreed_unit_price_usd=quote.unit_price if quote.currency == "USD" else None,
        agreed_total_usd=total if quote.currency == "USD" else None,
        agreed_unit_price=quote.unit_price,
        agreed_total=total,
        currency=quote.currency,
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
    return _build_order_outs(db, [order], auth)[0]


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)
    return _build_order_outs(db, [order], auth)[0]


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth, lock=True)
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
    _notify_order_counterparty(db, order, auth, "order_updated", f"Status recorded as {order.status}.")
    db.commit()
    db.refresh(order)
    return _build_order_outs(db, [order], auth)[0]


@router.post("/{order_id}/shipments", response_model=ShipmentStatusOut, status_code=status.HTTP_201_CREATED)
def add_shipment_or_document_status(
    order_id: uuid.UUID,
    payload: ShipmentStatusCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ShipmentStatusOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth, lock=True)
    if auth.role == "moderator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Moderators have read-only shipment access.")

    if payload.file_id is not None:
        attached = db.get(StoredFile, payload.file_id)
        assert_stored_file_attachable(
            attached,
            actor_org_id=auth.org_id,
            participant_org_ids=(order.buyer_org_id, order.supplier_org_id),
            actor_role=auth.role,
            expected_purpose="trade_document",
            detail="Trade document file not found.",
        )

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
    _notify_order_counterparty(db, order, auth, "order_milestone", f"Manual milestone recorded: {item.doc_or_milestone_name}.")
    db.commit()
    db.refresh(item)
    return _build_shipment_outs(db, [item], auth)[0]


@router.patch("/{order_id}/shipments/{milestone_id}", response_model=ShipmentStatusOut)
def update_shipment_or_document_status(
    order_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: ShipmentStatusPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ShipmentStatusOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth, lock=True)
    if auth.role == "moderator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Moderators have read-only shipment access.")

    item = db.get(ShipmentDocumentStatus, milestone_id)
    if not item or item.order_id != order.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone or document status not found.")

    if payload.file_id is not None:
        attached = db.get(StoredFile, payload.file_id)
        assert_stored_file_attachable(
            attached,
            actor_org_id=auth.org_id,
            participant_org_ids=(order.buyer_org_id, order.supplier_org_id),
            actor_role=auth.role,
            expected_purpose="trade_document",
            detail="Trade document file not found.",
        )
        item.file_id = payload.file_id

    if payload.status is not None:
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
                metadata={"order_id": str(order.id), "milestone": item.doc_or_milestone_name},
            )
        except TransitionViolation as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    effective_note = payload.reference_note if payload.reference_note is not None else payload.notes
    if effective_note is not None:
        item.reference_note = effective_note.strip() or None
    item.updated_by_user_id = auth.user_id

    record_audit_log(
        db,
        action="order.shipment_milestone_updated",
        resource_type="shipment_document_status",
        resource_id=str(item.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"order_id": str(order.id), "status": item.status},
    )
    _notify_order_counterparty(db, order, auth, "order_milestone", f"Manual milestone updated: {item.doc_or_milestone_name}.")
    db.commit()
    db.refresh(item)
    return _build_shipment_outs(db, [item], auth)[0]


@router.post("/{order_id}/documents", response_model=TradeDocumentUploadOut, status_code=status.HTTP_201_CREATED)
async def upload_order_trade_document(
    order_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> TradeDocumentUploadOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)
    if auth.role == "moderator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Moderators have read-only order access.")

    settings = get_settings()
    data = await _read_upload_with_limit(file, settings.MAX_UPLOAD_BYTES)
    guard_storage(db, auth.org_id, len(data))
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).first()
    if quota and (quota.storage_bytes_used + len(data) > quota.storage_bytes_limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Organization private storage quota exceeded.",
        )

    sec = getattr(request.app.state, "security_runtime", None)
    if sec is not None:
        sec.quotas.consume(str(auth.org_id), "uploads", 1)
        sec.quotas.consume(str(auth.org_id), "storage_bytes", len(data))

    storage = get_storage()
    stored = await save_private_upload_async(
        storage,
        org_id=auth.org_id,
        purpose="trade_document",
        filename=file.filename or "trade_document.pdf",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )

    stored_file = StoredFile(
        organization_id=auth.org_id,
        uploaded_by_user_id=auth.user_id,
        purpose="trade_document",
        original_filename=stored.safe_filename,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256_hex=stored.sha256_hex,
        storage_key=stored.storage_key,
        quarantine_status=stored.quarantine_status,
        is_private=True,
    )
    db.add(stored_file)
    if quota:
        quota.storage_bytes_used += stored.size_bytes
    db.flush()

    record_audit_log(
        db,
        action="order.document_uploaded",
        resource_type="stored_file",
        resource_id=str(stored_file.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"order_id": str(order.id), "size_bytes": stored.size_bytes},
    )
    db.commit()
    db.refresh(stored_file)
    return TradeDocumentUploadOut(
        file_id=stored_file.id,
        original_filename=stored_file.original_filename,
        content_type=stored_file.content_type,
        size_bytes=stored_file.size_bytes,
    )


@router.get("/{order_id}/documents/{file_id}")
async def download_order_trade_document(
    order_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = _get_party_order(db, order_id, auth)

    linked_doc = (
        db.query(ShipmentDocumentStatus.id)
        .filter(
            ShipmentDocumentStatus.order_id == order.id,
            ShipmentDocumentStatus.file_id == file_id,
        )
        .first()
    )
    own_file = db.get(StoredFile, file_id)
    if (
        not linked_doc
        and not (own_file and own_file.purpose == "trade_document")
        and auth.role not in {"admin", "moderator"}
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trade document not found.")

    set_rls_context(db, bypass=True)
    try:
        stored: Optional[StoredFile] = db.get(StoredFile, file_id)
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    stored = assert_stored_file_allowed_for_parties(
        stored,
        allowed_org_ids=(order.buyer_org_id, order.supplier_org_id),
        expected_purpose="trade_document",
        require_linked=bool(linked_doc),
        require_clean=True,
        detail="Trade document not found.",
    )

    storage = get_storage()
    presigned_url = await create_presigned_download_url_async(
        storage,
        storage_key=stored.storage_key,
        expires_seconds=get_settings().DOWNLOAD_TOKEN_EXPIRE_SECONDS,
    )
    record_audit_log(
        db,
        action="order.document_downloaded",
        resource_type="stored_file",
        resource_id=str(stored.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"order_id": str(order.id)},
    )
    db.commit()
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    data = await read_private_bytes_async(storage, stored.storage_key)
    return Response(
        content=data,
        media_type=stored.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{stored.original_filename}"',
            "Cache-Control": "no-store",
        },
    )
