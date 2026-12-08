"""Private inquiry threads and messaging endpoints (strict participant isolation)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.api.v1.auth import check_turnstile_if_applicable
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import InquiryThread, Message, Organization
from app.schemas.trade import InquiryCreate, InquiryOut, MessageCreate, MessageOut
from app.services.audit import record_audit_log
from app.services.notifications import notify_organization

router = APIRouter(prefix="/inquiries", tags=["inquiries"])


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
    return [InquiryOut.model_validate(r) for r in rows]


@router.post("", response_model=InquiryOut, status_code=status.HTTP_201_CREATED)
def create_inquiry(
    payload: InquiryCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> InquiryOut:
    check_turnstile_if_applicable(request, payload.turnstile_token)
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    if auth.role == "supplier":
        if not payload.buyer_org_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="buyer_org_id is required.")
        buyer_org_id = payload.buyer_org_id
        supplier_org_id = auth.org_id
    else:
        if not payload.supplier_org_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="supplier_org_id is required.")
        buyer_org_id = auth.org_id
        supplier_org_id = payload.supplier_org_id

    if buyer_org_id == supplier_org_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot open inquiry with own org.")

    # Verify counterparty organization exists
    set_rls_context(db, bypass=True)
    counterparty_id = supplier_org_id if auth.org_id == buyer_org_id else buyer_org_id
    if not db.get(Organization, counterparty_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Counterparty organization not found.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    thread = InquiryThread(
        subject=payload.subject.strip(),
        buyer_org_id=buyer_org_id,
        supplier_org_id=supplier_org_id,
        rfq_id=payload.rfq_id,
        product_id=payload.product_id,
        status="open",
        is_demo=auth.org.is_demo,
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
        title=f"New trade inquiry: {thread.subject}",
        body="You received a new trade message on AGROVERSE AI.",
        link_url=f"/inquiries/{thread.id}",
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
    return InquiryOut.model_validate(thread)


@router.get("/{thread_id}/messages", response_model=list[MessageOut])
def list_messages(
    thread_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[MessageOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    thread = _get_participant_thread(db, thread_id, auth)
    rows = db.query(Message).filter(Message.thread_id == thread.id).order_by(asc(Message.created_at)).all()
    return [MessageOut.model_validate(m) for m in rows]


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

    msg = Message(
        thread_id=thread.id,
        sender_user_id=auth.user_id,
        sender_org_id=auth.org_id,
        body=payload.body.strip(),
        attachment_file_id=payload.attachment_file_id,
        is_demo=thread.is_demo or auth.org.is_demo,
    )
    db.add(msg)
    counterparty_id = (
        thread.supplier_org_id if auth.org_id == thread.buyer_org_id else thread.buyer_org_id
    )
    notify_organization(
        db,
        organization_id=counterparty_id,
        kind="message_received",
        title=f"New message in {thread.subject}",
        body="A counterparty posted a reply.",
        link_url=f"/inquiries/{thread.id}",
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
    return MessageOut.model_validate(msg)
