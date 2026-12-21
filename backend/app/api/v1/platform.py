"""Notifications, consent-aware aggregate analytics, and privacy data export/deletion endpoints."""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core.categories import AGRI_CATEGORIES
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, hash_password, verify_password
from app.models import (
    RFQ,
    AgentMemory,
    AgentMemoryPreference,
    AnalyticsEvent,
    AskConversation,
    DataRequest,
    Notification,
    OrderRecord,
    RefreshToken,
    ResearchJob,
    SavedLead,
    SupportRequest,
)
from app.models.support import SupportArticleVote, SupportAttachment, SupportMessage, SupportPreference
from app.schemas.compliance import (
    AnalyticsEventCreate,
    DataRequestCreate,
    DataRequestOut,
    NotificationOut,
)
from app.services.audit import record_audit_log
from app.services.localization import localize_notification
from app.services.storage import delete_private_object_async, get_storage

router = APIRouter(tags=["notifications-analytics-privacy"])

@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[NotificationOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(Notification)
        .filter(Notification.user_id == auth.user_id)
        .order_by(desc(Notification.created_at))
        .limit(50)
        .all()
    )
    browser_locale = request.headers.get("accept-language", "en").split(",")[0].split("-")[0].lower()
    locale = (auth.user.regional_preferences or {}).get("locale", browser_locale)
    result = []
    for row in rows:
        item = NotificationOut.model_validate(row)
        title, body, translated = localize_notification(item.title, item.body, locale)
        if translated:
            item = item.model_copy(update={"title": title, "body": body, "translation_language": locale,
                                           "original_title": item.title, "original_body": item.body})
        result.append(item)
    return result


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> NotificationOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    notif = db.get(Notification, notification_id)
    if not notif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    if notif.user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-user notification denied.")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return NotificationOut.model_validate(notif)


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    db.query(Notification).filter(
        Notification.user_id == auth.user_id, Notification.is_read.is_(False)
    ).update({"is_read": True})
    db.commit()
    return {"status": "all_read"}


@router.post("/analytics/events", status_code=status.HTTP_202_ACCEPTED)
def record_analytics_event(
    payload: AnalyticsEventCreate,
    db: Session = Depends(get_rls_db),
) -> dict[str, str | bool]:
    if not payload.consent_granted:
        return {"stored": False, "reason": "consent_not_granted"}

    # Store only aggregate values with a known shape. Free-form strings and nested
    # objects can contain personal information under arbitrary keys.
    sanitized_props = {}
    for key in ("result_count", "filter_count"):
        value = payload.properties_json.get(key)
        if type(value) is int and 0 <= value <= 1_000_000:
            sanitized_props[key] = value
    if payload.properties_json.get("scope") in ("products", "suppliers", "buyers", "categories"):
        sanitized_props["scope"] = payload.properties_json["scope"]
    ev = AnalyticsEvent(
        event_name=payload.event_name,
        session_anonymous_id=(payload.session_anonymous_id if
            re.fullmatch(r"anon(?:-[A-Za-z0-9]{1,16})?", payload.session_anonymous_id) else "anon"),
        category_slug=payload.category_slug if payload.category_slug in AGRI_CATEGORIES else None,
        country_code=(payload.country_code.upper() if payload.country_code and
                      re.fullmatch(r"[A-Za-z]{2}", payload.country_code) else None),
        consent_granted=True,
        properties_json=sanitized_props,
    )
    db.add(ev)
    db.commit()
    return {"stored": True, "id": str(ev.id)}


@router.get("/privacy/requests", response_model=list[DataRequestOut])
def list_privacy_requests(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[DataRequestOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(DataRequest)
    if auth.role != "admin":
        query = query.filter(DataRequest.organization_id == auth.org_id, DataRequest.user_id == auth.user_id)
    rows = query.order_by(desc(DataRequest.created_at)).all()
    return [DataRequestOut.model_validate(r) for r in rows]


def _build_export_payload(db: Session, auth: AuthContext) -> dict:
    rfqs = db.query(RFQ).filter(RFQ.buyer_org_id == auth.org_id).all()
    leads = db.query(SavedLead).filter(SavedLead.organization_id == auth.org_id).all()
    orders = (
        db.query(OrderRecord)
        .filter(
            or_(
                OrderRecord.buyer_org_id == auth.org_id,
                OrderRecord.supplier_org_id == auth.org_id,
            )
        )
        .all()
    )
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": {
            "id": str(auth.user.id),
            "email": auth.user.email,
            "full_name": auth.user.full_name,
        },
        "organization": {
            "id": str(auth.org.id),
            "name": auth.org.name,
            "country": auth.org.country,
            "org_type": auth.org.org_type,
        },
        "rfq_count": len(rfqs),
        "saved_lead_count": len(leads),
        "order_count": len(orders),
        "support_requests": [
            {"id": str(row.id), "topic": row.topic, "subject": row.subject, "message": row.message,
             "status": row.status, "priority": row.priority, "rating": row.rating, "feedback_type": row.feedback_type,
             "reply": row.reply, "created_at": row.created_at.isoformat(),
             "messages": [{"body": m.body, "staff": m.staff, "created_at": m.created_at.isoformat()}
                          for m in db.query(SupportMessage).filter_by(request_id=row.id, internal=False)
                          .order_by(SupportMessage.created_at).all()],
             "attachments": [{"filename": a.filename, "size_bytes": a.size_bytes}
                             for a in db.query(SupportAttachment).filter_by(request_id=row.id).all()]}
            for row in db.query(SupportRequest).filter(
                SupportRequest.user_id == auth.user_id, SupportRequest.organization_id == auth.org_id
            ).order_by(SupportRequest.created_at.desc()).all()
        ],
        "retention_notice": (
            "Agreed commercial trade records and compliance audit logs may be retained "
            "for statutory tax, export-control, and dispute obligations."
        ),
    }


@router.post("/privacy/requests", response_model=DataRequestOut, status_code=status.HTTP_201_CREATED)
async def submit_privacy_request(
    payload: DataRequestCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> DataRequestOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    now = datetime.now(timezone.utc)

    if payload.request_type == "export":
        export_json = _build_export_payload(db, auth)
        dr = DataRequest(
            user_id=auth.user_id,
            organization_id=auth.org_id,
            request_type="export",
            status="completed",
            reason=payload.reason,
            retention_notice=export_json["retention_notice"],
            export_payload_json=export_json,
            completed_at=now,
        )
    elif payload.request_type == "deletion":
        if not payload.password or not verify_password(payload.password, auth.user.password_hash):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Password confirmation required.")
        # Check if organization has agreed trade orders requiring statutory retention
        has_orders = (
            db.query(OrderRecord)
            .filter(
                or_(
                    OrderRecord.buyer_org_id == auth.org_id,
                    OrderRecord.supplier_org_id == auth.org_id,
                )
            )
            .first()
            is not None
        )
        # Deactivate personal profile & scrub personal phone while retaining statutory trade ledger if orders exist
        set_rls_context(db, bypass=True)
        attachments = db.query(SupportAttachment.storage_key).join(
            SupportRequest, SupportRequest.id == SupportAttachment.request_id
        ).filter(SupportRequest.user_id == auth.user_id).all()
        # Keep the request pending if private object deletion fails. Storage deletion is idempotent.
        if attachments:
            storage = get_storage()
            for (key,) in attachments:
                await delete_private_object_async(storage, key)
        db.query(SupportRequest).filter(SupportRequest.user_id == auth.user_id).delete(synchronize_session=False)
        db.query(SupportArticleVote).filter(SupportArticleVote.user_id == auth.user_id).delete(synchronize_session=False)
        db.query(SupportPreference).filter(SupportPreference.user_id == auth.user_id).delete(synchronize_session=False)
        # ASK conversations and saved memories are personal to this account.
        # Remove private job payloads attached to those conversations as well.
        private_conversations = db.query(AskConversation.id).filter(AskConversation.user_id == auth.user_id)
        db.query(ResearchJob).filter(
            ResearchJob.requested_by_user_id == auth.user_id,
            ResearchJob.conversation_id.in_(private_conversations.statement),
        ).delete(synchronize_session=False)
        db.query(AskConversation).filter(AskConversation.user_id == auth.user_id).delete(synchronize_session=False)
        db.query(AgentMemory).filter(AgentMemory.user_id == auth.user_id).delete(synchronize_session=False)
        db.query(AgentMemoryPreference).filter(AgentMemoryPreference.user_id == auth.user_id).delete(
            synchronize_session=False
        )
        # Keep request history while removing previously stored personal export contents.
        db.query(DataRequest).filter(DataRequest.user_id == auth.user_id).update(
            {DataRequest.export_payload_json: None, DataRequest.reason: None}, synchronize_session=False
        )
        auth.user.phone = None
        auth.user.is_active = False
        auth.user.deleted_at = now
        auth.user.full_name = f"Deleted User {str(auth.user.id)[:8]}"
        auth.user.email = f"deleted-{auth.user.id}@deleted.invalid"
        auth.user.password_hash = hash_password(secrets.token_urlsafe(32))
        auth.user.is_verified_email = False
        db.query(RefreshToken).filter(
            RefreshToken.user_id == auth.user_id, RefreshToken.revoked_at.is_(None)
        ).update({"revoked_at": now})
        if has_orders:
            req_status = "partially_retained"
            notice = (
                "Personal contact fields cleared; agreed trade orders and audit logs are lawfully retained "
                "for statutory export/accounting compliance and anonymized in backup rotation."
            )
        else:
            req_status = "completed"
            notice = (
                "Account deactivated and personal identifiers scrubbed from active database; "
                "immutable backups expire per backup retention schedule."
            )
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
        dr = DataRequest(
            user_id=auth.user_id,
            organization_id=auth.org_id,
            request_type="deletion",
            status=req_status,
            reason=payload.reason,
            retention_notice=notice,
            completed_at=now,
        )
    else:
        dr = DataRequest(
            user_id=auth.user_id,
            organization_id=auth.org_id,
            request_type=payload.request_type,
            status="pending",
            reason=payload.reason,
            retention_notice="Correction request queued for compliance review.",
        )

    db.add(dr)
    record_audit_log(
        db,
        action=f"privacy.{payload.request_type}_requested",
        resource_type="data_request",
        resource_id=str(auth.user_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": dr.status},
    )
    db.commit()
    db.refresh(dr)
    return DataRequestOut.model_validate(dr)


@router.get("/privacy/export")
def export_my_data(
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    payload = _build_export_payload(db, auth)
    record_audit_log(
        db,
        action="privacy.export_downloaded",
        resource_type="user",
        resource_id=str(auth.user_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    return payload
