"""Durable suppression records for bounces, complaints, and unsubscribes."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import EmailSuppression


def normalize_email(value: str) -> str:
    return value.strip().lower()


def is_email_suppressed(db: Session, email: str) -> bool:
    normalized = normalize_email(email)
    if not normalized:
        return False
    return (
        db.query(EmailSuppression.id)
        .filter(EmailSuppression.normalized_email == normalized)
        .first()
        is not None
    )


def record_email_suppression(
    db: Session,
    *,
    email: str,
    reason: str,
    provider: str,
    provider_event_id: str | None = None,
    commit: bool = True,
) -> EmailSuppression:
    normalized = normalize_email(email)
    row = (
        db.query(EmailSuppression)
        .filter(EmailSuppression.normalized_email == normalized)
        .one_or_none()
    )
    if row is None:
        row = EmailSuppression(
            normalized_email=normalized,
            reason=reason[:40],
            provider=provider[:40],
            provider_event_id=(provider_event_id or "")[:180] or None,
        )
        db.add(row)
    else:
        row.reason = reason[:40]
        row.provider = provider[:40]
        row.provider_event_id = (provider_event_id or "")[:180] or None
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return row
