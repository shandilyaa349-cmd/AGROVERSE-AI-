"""Transactional email readiness and provider feedback endpoints."""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import AdminSessionLocal
from app.core.security import AuthContext, require_roles
from app.services.email import get_email_status
from app.services.email_suppressions import record_email_suppression

router = APIRouter(prefix="/email", tags=["transactional-email"])

_SUPPRESSION_EVENTS = {
    "email.bounced": "bounce",
    "email.complained": "complaint",
    "email.spam": "complaint",
    "email.unsubscribed": "unsubscribe",
    "email.unsubscribe": "unsubscribe",
}


@router.get("/status")
def email_status(
    _auth: AuthContext = Depends(require_roles("moderator", "admin")),
) -> dict[str, object]:
    """Expose readiness without returning provider credentials."""
    return get_email_status()


def _event_recipients(data: dict[str, Any]) -> list[str]:
    values: list[Any] = [data.get("email"), data.get("recipient")]
    recipients = data.get("to")
    if isinstance(recipients, list):
        values.extend(recipients)
    elif recipients:
        values.append(recipients)
    contact = data.get("contact")
    if isinstance(contact, dict):
        values.append(contact.get("email"))
    return sorted({str(value).strip().lower() for value in values if isinstance(value, str) and "@" in value})


@router.post("/webhooks/resend", status_code=status.HTTP_202_ACCEPTED)
def receive_resend_webhook(
    payload: dict[str, Any],
    request: Request,
    x_email_webhook_secret: str | None = Header(default=None),
    x_webhook_secret: str | None = Header(default=None),
) -> dict[str, object]:
    settings = get_settings()
    provided_secret = x_email_webhook_secret or x_webhook_secret or ""
    expected_secret = settings.EMAIL_WEBHOOK_SECRET.strip()
    if not expected_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email webhook secret is not configured.",
        )
    if not hmac.compare_digest(provided_secret, expected_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret.")

    event_type = str(payload.get("type") or "").lower()
    reason = _SUPPRESSION_EVENTS.get(event_type)
    if reason is None:
        return {"accepted": True, "suppressed": 0, "event_type": event_type or "unknown"}

    raw_data = payload.get("data")
    data = raw_data if isinstance(raw_data, dict) else {}
    recipients = _event_recipients(data)
    event_id = str(payload.get("id") or data.get("id") or "")[:180] or None
    db: Session = AdminSessionLocal()
    try:
        for recipient in recipients:
            record_email_suppression(
                db,
                email=recipient,
                reason=reason,
                provider="resend",
                provider_event_id=event_id,
            )
    finally:
        db.close()
    return {"accepted": True, "suppressed": len(recipients), "event_type": event_type}
