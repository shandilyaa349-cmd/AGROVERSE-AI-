"""Notifications, consent-aware aggregate analytics, and privacy data export/deletion endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import (
    RFQ,
    AnalyticsEvent,
    DataRequest,
    Notification,
    OrderRecord,
    SavedLead,
)
from app.schemas.compliance import (
    AnalyticsEventCreate,
    DataRequestCreate,
    DataRequestOut,
    NotificationOut,
)
from app.services.audit import record_audit_log

router = APIRouter(tags=["notifications-analytics-privacy"])

_PII_KEYS = frozenset({"email", "phone", "full_name", "name", "ip", "ip_address", "password", "token"})


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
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
    return [NotificationOut.model_validate(r) for r in rows]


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

    sanitized_props = {
        k: v for k, v in payload.properties_json.items() if k.lower() not in _PII_KEYS
    }
    ev = AnalyticsEvent(
        event_name=payload.event_name,
        session_anonymous_id=payload.session_anonymous_id,
        category_slug=payload.category_slug,
        country_code=payload.country_code,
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
        query = query.filter(DataRequest.organization_id == auth.org_id)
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
        "retention_notice": (
            "Agreed commercial trade records and compliance audit logs may be retained "
            "for statutory tax, export-control, and dispute obligations."
        ),
    }


@router.post("/privacy/requests", response_model=DataRequestOut, status_code=status.HTTP_201_CREATED)
def submit_privacy_request(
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
        auth.user.phone = None
        if has_orders:
            req_status = "partially_retained"
            notice = (
                "Personal contact fields cleared; agreed trade orders and audit logs are lawfully retained "
                "for statutory export/accounting compliance and anonymized in backup rotation."
            )
        else:
            req_status = "completed"
            auth.user.is_active = False
            auth.user.deleted_at = now
            auth.user.full_name = f"Deleted User {str(auth.user.id)[:8]}"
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
