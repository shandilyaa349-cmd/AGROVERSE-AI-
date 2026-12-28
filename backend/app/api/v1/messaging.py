"""Private inquiry threads and messaging endpoints (strict participant isolation)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.api.v1.auth import check_turnstile_if_applicable
from app.api.v1.verification import _read_upload_with_limit
from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, has_trade_capability
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import (
    RFQ,
    Company,
    InquiryThread,
    Message,
    OrderRecord,
    Organization,
    OrgQuota,
    Product,
    Quote,
    StoredFile,
)
from app.schemas.trade import (
    InquiryAttachmentOut,
    InquiryCreate,
    InquiryOut,
    InquiryStatusPatch,
    MessageCreate,
    MessageOut,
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

router = APIRouter(prefix="/inquiries", tags=["inquiries"])


def _build_inquiry_outs(
    db: Session,
    threads: list[InquiryThread],
    auth: AuthContext,
) -> list[InquiryOut]:
    if not threads:
        return []
    thread_ids = [t.id for t in threads]
    counterparty_org_ids = list(
        {
            (t.supplier_org_id if auth.org_id == t.buyer_org_id else t.buyer_org_id)
            for t in threads
        }
    )
    product_ids = list({t.product_id for t in threads if t.product_id is not None})
    rfq_ids = list({t.rfq_id for t in threads if t.rfq_id is not None})

    comp_by_org: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
    org_names: dict[uuid.UUID, str] = {}
    prod_titles: dict[uuid.UUID, str] = {}
    rfq_titles: dict[uuid.UUID, str] = {}
    msg_counts: dict[uuid.UUID, int] = {}
    unread_counts: dict[uuid.UUID, int] = {t.id: 0 for t in threads}
    last_previews: dict[uuid.UUID, str] = {}

    last_read_by_thread: dict[uuid.UUID, Optional[datetime]] = {}
    for t in threads:
        if auth.org_id == t.buyer_org_id:
            last_read_by_thread[t.id] = t.buyer_last_read_at
        elif auth.org_id == t.supplier_org_id:
            last_read_by_thread[t.id] = t.supplier_last_read_at
        else:
            last_read_by_thread[t.id] = None

    set_rls_context(db, bypass=True)
    try:
        comp_rows = (
            db.query(Company.organization_id, Company.id, Company.display_name)
            .filter(Company.organization_id.in_(counterparty_org_ids))
            .all()
        )
        for oid, cid, cname in comp_rows:
            comp_by_org[oid] = (cid, cname)

        missing_orgs = [oid for oid in counterparty_org_ids if oid not in comp_by_org]
        if missing_orgs:
            for oid, oname in (
                db.query(Organization.id, Organization.name)
                .filter(Organization.id.in_(missing_orgs))
                .all()
            ):
                org_names[oid] = oname

        if product_ids:
            prod_titles = {
                pid: title
                for pid, title in db.query(Product.id, Product.title)
                .filter(Product.id.in_(product_ids))
                .all()
            }
        if rfq_ids:
            rfq_titles = {
                rid: title
                for rid, title in db.query(RFQ.id, RFQ.title)
                .filter(RFQ.id.in_(rfq_ids))
                .all()
            }

        recent_msgs = (
            db.query(Message.thread_id, Message.sender_org_id, Message.body, Message.created_at)
            .filter(Message.thread_id.in_(thread_ids))
            .order_by(desc(Message.created_at))
            .all()
        )
        for tid, sender_org_id, body, created_at in recent_msgs:
            msg_counts[tid] = msg_counts.get(tid, 0) + 1
            if tid not in last_previews and body:
                trimmed = body.strip()
                last_previews[tid] = f"{trimmed[:117]}..." if len(trimmed) > 120 else trimmed
            if sender_org_id != auth.org_id and auth.role != "admin":
                lr = last_read_by_thread.get(tid)
                msg_ts = created_at.replace(tzinfo=timezone.utc) if created_at and created_at.tzinfo is None else created_at
                lr_ts = lr.replace(tzinfo=timezone.utc) if lr and lr.tzinfo is None else lr
                if lr_ts is None or (msg_ts is not None and msg_ts > lr_ts):
                    unread_counts[tid] = unread_counts.get(tid, 0) + 1
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    out: list[InquiryOut] = []
    for t in threads:
        cp_org_id = t.supplier_org_id if auth.org_id == t.buyer_org_id else t.buyer_org_id
        cp_comp = comp_by_org.get(cp_org_id)
        is_participant = auth.org_id in {t.buyer_org_id, t.supplier_org_id}
        out.append(
            InquiryOut(
                id=t.id,
                subject=t.subject,
                buyer_org_id=t.buyer_org_id,
                supplier_org_id=t.supplier_org_id,
                rfq_id=t.rfq_id,
                order_id=t.order_id,
                product_id=t.product_id,
                status=t.status,
                is_demo=t.is_demo,
                counterparty_company_id=cp_comp[0] if cp_comp else None,
                counterparty_company_name=cp_comp[1] if cp_comp else org_names.get(cp_org_id),
                product_title=prod_titles.get(t.product_id) if t.product_id else None,
                rfq_title=rfq_titles.get(t.rfq_id) if t.rfq_id else None,
                message_count=msg_counts.get(t.id, 0),
                unread_count=unread_counts.get(t.id, 0) if is_participant else 0,
                last_message_preview=last_previews.get(t.id),
                created_at=t.created_at,
            )
        )
    return out


def _build_message_outs(
    db: Session,
    messages: list[Message],
    auth: AuthContext,
) -> list[MessageOut]:
    if not messages:
        return []
    file_ids = list({m.attachment_file_id for m in messages if m.attachment_file_id is not None})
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
        MessageOut(
            id=m.id,
            thread_id=m.thread_id,
            sender_user_id=m.sender_user_id,
            sender_org_id=m.sender_org_id,
            body=m.body,
            attachment_file_id=m.attachment_file_id,
            attachment_filename=filenames.get(m.attachment_file_id) if m.attachment_file_id else None,
            is_demo=m.is_demo,
            created_at=m.created_at,
        )
        for m in messages
    ]


def _get_participant_thread(db: Session, thread_id: uuid.UUID, auth: AuthContext) -> InquiryThread:
    thread = db.get(InquiryThread, thread_id)
    if not thread:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inquiry thread not found.")
    if auth.role == "admin":
        return thread
    if auth.org_id not in {thread.buyer_org_id, thread.supplier_org_id}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a participant in this inquiry.")
    return thread


@router.get("", response_model=list[InquiryOut])
def list_inquiries(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[InquiryOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(InquiryThread)
    if auth.role != "admin":
        query = query.filter(
            or_(
                InquiryThread.buyer_org_id == auth.org_id,
                InquiryThread.supplier_org_id == auth.org_id,
            )
        )
    rows = query.order_by(desc(InquiryThread.updated_at)).all()
    return _build_inquiry_outs(db, rows, auth)


@router.post("", response_model=InquiryOut, status_code=status.HTTP_201_CREATED)
def create_inquiry(
    payload: InquiryCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> InquiryOut:
    check_turnstile_if_applicable(request, payload.turnstile_token)
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    is_buyer = has_trade_capability(db, auth, "buyer")
    is_supplier = has_trade_capability(db, auth, "supplier")

    if is_supplier and payload.buyer_org_id and not payload.supplier_org_id:
        buyer_org_id = payload.buyer_org_id
        supplier_org_id = auth.org_id
    elif is_buyer and payload.supplier_org_id and not payload.buyer_org_id:
        buyer_org_id = auth.org_id
        supplier_org_id = payload.supplier_org_id
    elif auth.role == "admin" and payload.buyer_org_id and payload.supplier_org_id:
        buyer_org_id = payload.buyer_org_id
        supplier_org_id = payload.supplier_org_id
    elif is_supplier and not is_buyer:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="buyer_org_id is required.")
    elif is_buyer and not is_supplier:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="supplier_org_id is required.")
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either supplier_org_id or buyer_org_id is required.",
        )

    if buyer_org_id == supplier_org_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot open inquiry with own org.")

    rfq_id = payload.rfq_id
    set_rls_context(db, bypass=True)
    try:
        if payload.order_id:
            order = db.get(OrderRecord, payload.order_id)
            if not order or (order.buyer_org_id, order.supplier_org_id) != (buyer_org_id, supplier_org_id):
                raise HTTPException(status_code=404, detail="Order not found for these participants.")
            if rfq_id and rfq_id != order.rfq_id:
                raise HTTPException(status_code=422, detail="Order and RFQ do not match.")
            rfq_id = order.rfq_id
        if rfq_id:
            rfq = db.get(RFQ, rfq_id)
            has_quote = db.query(Quote.id).filter(Quote.rfq_id == rfq_id,
                Quote.supplier_org_id == supplier_org_id).first()
            if not rfq or rfq.buyer_org_id != buyer_org_id or not (rfq.is_public_to_suppliers or has_quote):
                raise HTTPException(status_code=404, detail="RFQ not found for these participants.")
        if payload.product_id:
            product = db.get(Product, payload.product_id)
            if not product or product.organization_id != supplier_org_id:
                raise HTTPException(status_code=404, detail="Product not found for this supplier.")
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role)

    # Verify counterparty organization exists
    set_rls_context(db, bypass=True)
    counterparty_id = supplier_org_id if auth.org_id == buyer_org_id else buyer_org_id
    if not db.get(Organization, counterparty_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Counterparty organization not found.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    now = datetime.now(timezone.utc)
    thread = InquiryThread(
        subject=payload.subject.strip(),
        buyer_org_id=buyer_org_id,
        supplier_org_id=supplier_org_id,
        rfq_id=rfq_id,
        order_id=payload.order_id,
        product_id=payload.product_id,
        status="open",
        is_demo=auth.org.is_demo,
        buyer_last_read_at=now if auth.org_id == buyer_org_id else None,
        supplier_last_read_at=now if auth.org_id == supplier_org_id else None,
    )
    db.add(thread)
    db.flush()

    db.add(
        Message(
            thread_id=thread.id,
            sender_user_id=auth.user_id,
            sender_org_id=auth.org_id,
            body=payload.initial_message.strip(),
            is_demo=auth.org.is_demo,
        )
    )
    notify_organization(
        db,
        organization_id=counterparty_id,
        kind="inquiry_received",
        title=f"New trade inquiry: {thread.subject}"[:200],
        body="You received a new trade message on AGROVERSE AI.",
        link_url=f"/inquiries?thread={thread.id}",
    )
    record_audit_log(
        db,
        action="inquiry.created",
        resource_type="inquiry_thread",
        resource_id=str(thread.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    db.refresh(thread)
    return _build_inquiry_outs(db, [thread], auth)[0]


@router.patch("/{thread_id}", response_model=InquiryOut)
def update_inquiry_status(
    thread_id: uuid.UUID,
    payload: InquiryStatusPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> InquiryOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    try:
        apply_state_transition(
            db,
            thread,
            "status",
            payload.status,
            workflow="inquiry",
            actor_role=auth.role,
            resource_type="inquiry_thread",
            resource_id=thread.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            request=request,
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    db.refresh(thread)
    return _build_inquiry_outs(db, [thread], auth)[0]


@router.post("/{thread_id}/read", response_model=InquiryOut)
def mark_inquiry_read(
    thread_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> InquiryOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    now = datetime.now(timezone.utc)
    if auth.org_id == thread.buyer_org_id:
        thread.buyer_last_read_at = now
    elif auth.org_id == thread.supplier_org_id:
        thread.supplier_last_read_at = now
    db.commit()
    db.refresh(thread)
    return _build_inquiry_outs(db, [thread], auth)[0]


@router.get("/{thread_id}/messages", response_model=list[MessageOut])
def list_messages(
    thread_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[MessageOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    rows = db.query(Message).filter(Message.thread_id == thread.id).order_by(asc(Message.created_at)).all()
    return _build_message_outs(db, rows, auth)


@router.post("/{thread_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def send_message(
    thread_id: uuid.UUID,
    payload: MessageCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> MessageOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    if thread.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Inquiry thread is closed.")

    if payload.attachment_file_id is not None:
        attached = db.get(StoredFile, payload.attachment_file_id)
        assert_stored_file_attachable(
            attached,
            actor_org_id=auth.org_id,
            participant_org_ids=(thread.buyer_org_id, thread.supplier_org_id),
            actor_role=auth.role,
            expected_purpose="message_attachment",
            detail="Attachment file not found.",
        )

    now = datetime.now(timezone.utc)
    msg = Message(
        thread_id=thread.id,
        sender_user_id=auth.user_id,
        sender_org_id=auth.org_id,
        body=payload.body.strip(),
        attachment_file_id=payload.attachment_file_id,
        is_demo=thread.is_demo or auth.org.is_demo,
    )
    db.add(msg)
    if auth.org_id == thread.buyer_org_id:
        thread.buyer_last_read_at = now
    elif auth.org_id == thread.supplier_org_id:
        thread.supplier_last_read_at = now
    thread.updated_at = now
    counterparty_id = (
        thread.supplier_org_id if auth.org_id == thread.buyer_org_id else thread.buyer_org_id
    )
    notify_organization(
        db,
        organization_id=counterparty_id,
        kind="message_received",
        title=f"New message in {thread.subject}"[:200],
        body="A counterparty posted a reply.",
        link_url=f"/inquiries?thread={thread.id}",
    )
    record_audit_log(
        db,
        action="message.sent",
        resource_type="message",
        resource_id=str(thread.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    db.refresh(msg)
    return _build_message_outs(db, [msg], auth)[0]


@router.post("/{thread_id}/attachments", response_model=InquiryAttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload_inquiry_attachment(
    thread_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> InquiryAttachmentOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    if thread.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Inquiry thread is closed.")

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
        purpose="message_attachment",
        filename=file.filename or "attachment.pdf",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )

    stored_file = StoredFile(
        organization_id=auth.org_id,
        uploaded_by_user_id=auth.user_id,
        purpose="message_attachment",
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
        action="inquiry.attachment_uploaded",
        resource_type="stored_file",
        resource_id=str(stored_file.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"thread_id": str(thread.id), "size_bytes": stored.size_bytes},
    )
    db.commit()
    db.refresh(stored_file)
    return InquiryAttachmentOut(
        file_id=stored_file.id,
        original_filename=stored_file.original_filename,
        content_type=stored_file.content_type,
        size_bytes=stored_file.size_bytes,
    )


@router.get("/{thread_id}/attachments/{file_id}")
async def download_inquiry_attachment(
    thread_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)

    linked_msg = (
        db.query(Message.id)
        .filter(Message.thread_id == thread.id, Message.attachment_file_id == file_id)
        .first()
    )
    own_file = db.get(StoredFile, file_id)
    if (
        not linked_msg
        and not (own_file and own_file.purpose == "message_attachment")
        and auth.role != "admin"
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")

    set_rls_context(db, bypass=True)
    try:
        stored: Optional[StoredFile] = db.get(StoredFile, file_id)
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    stored = assert_stored_file_allowed_for_parties(
        stored,
        allowed_org_ids=(thread.buyer_org_id, thread.supplier_org_id),
        expected_purpose="message_attachment",
        require_linked=bool(linked_msg),
        require_clean=True,
        detail="Attachment not found.",
    )

    storage = get_storage()
    presigned_url = await create_presigned_download_url_async(
        storage,
        storage_key=stored.storage_key,
        expires_seconds=get_settings().DOWNLOAD_TOKEN_EXPIRE_SECONDS,
    )
    record_audit_log(
        db,
        action="inquiry.attachment_downloaded",
        resource_type="stored_file",
        resource_id=str(stored.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"thread_id": str(thread.id)},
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
