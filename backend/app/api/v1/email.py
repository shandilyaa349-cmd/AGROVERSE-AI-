"""Transactional email readiness and provider feedback endpoints."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_admin_session
from app.core.resend_webhook import verify_resend_signature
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


def _claim_webhook_event(db: Session, message_id: str) -> bool:
    """Claim an authenticated event in the same transaction as its side effects."""
    digest = hashlib.sha256(message_id.encode("utf-8")).hexdigest()
    return db.execute(text("""
        INSERT INTO webhook_receipts (provider, event_hash) VALUES ('resend', :digest)
        ON CONFLICT (provider, event_hash) DO NOTHING RETURNING event_hash
    """), {"digest": digest}).scalar_one_or_none() is not None


async def _read_request_body_limited(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Content-Length.") from None
        if declared_length < 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Content-Length.")
        if declared_length > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Resend webhook request exceeds the configured body limit.",
            )

    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > max_bytes - len(body):
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Resend webhook request exceeds the configured body limit.",
            )
        body.extend(chunk)
    return bytes(body)


@router.post("/webhooks/resend", status_code=status.HTTP_202_ACCEPTED)
async def receive_resend_webhook(request: Request) -> dict[str, object]:
    settings = get_settings()
    signing_secret = settings.EMAIL_WEBHOOK_SECRET.strip()
    if not signing_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resend webhook signing secret is not configured.",
        )
    raw_body = await _read_request_body_limited(request, min(int(settings.MAX_UPLOAD_BYTES), 256 * 1024))
    if not verify_resend_signature(
        raw_body=raw_body,
        message_id=request.headers.get("svix-id"),
        timestamp=request.headers.get("svix-timestamp"),
        signature_header=request.headers.get("svix-signature"),
        signing_secret=signing_secret,
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Resend webhook signature.")
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid webhook JSON.") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Webhook payload must be a JSON object.")

    event_type = str(payload.get("type") or "").lower()
    reason = _SUPPRESSION_EVENTS.get(event_type)
    if reason is None:
        return {"accepted": True, "suppressed": 0, "event_type": event_type or "unknown"}

    raw_data = payload.get("data")
    data = raw_data if isinstance(raw_data, dict) else {}
    recipients = _event_recipients(data)
    event_id = str(payload.get("id") or data.get("id") or "")[:180] or None
    db: Session = get_admin_session()
    try:
        if not _claim_webhook_event(db, request.headers["svix-id"]):
            db.rollback()
            return {"accepted": True, "suppressed": 0, "event_type": event_type, "duplicate": True}
        for recipient in recipients:
            record_email_suppression(
                db,
                email=recipient,
                reason=reason,
                provider="resend",
                provider_event_id=event_id,
                commit=False,
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return {"accepted": True, "suppressed": len(recipients), "event_type": event_type}
