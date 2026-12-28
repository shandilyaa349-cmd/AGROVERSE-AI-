"""Idempotency-Key helper for safely retrying mutating B2B trade requests."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import IdempotencyKey


def hash_request_payload(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lookup_idempotency(
    db: Session,
    *,
    org_id: uuid.UUID,
    method: str,
    path: str,
    idempotency_key: str | None,
    request_hash: str,
) -> tuple[int, dict[str, Any]] | None:
    """Return cached (status_code, response_body) if valid; raise 409 on payload mismatch."""
    key = (idempotency_key or "").strip()
    if not key:
        return None
    if len(key) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key must be 128 characters or fewer.",
        )
    now = datetime.now(timezone.utc)
    existing = (
        db.query(IdempotencyKey)
        .filter(
            IdempotencyKey.organization_id == org_id,
            IdempotencyKey.idempotency_key == key,
            IdempotencyKey.method == method.upper(),
            IdempotencyKey.path == path,
            IdempotencyKey.expires_at > now,
        )
        .first()
    )
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key was already used with a different request payload.",
        )
    return existing.status_code, existing.response_body


def record_idempotency(
    db: Session,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    method: str,
    path: str,
    idempotency_key: str | None,
    request_hash: str,
    status_code: int,
    response_body: dict[str, Any],
    ttl_hours: int = 24,
) -> None:
    key = (idempotency_key or "").strip()
    if not key:
        return
    now = datetime.now(timezone.utc)
    db.add(
        IdempotencyKey(
            organization_id=org_id,
            user_id=user_id,
            idempotency_key=key,
            method=method.upper(),
            path=path,
            request_hash=request_hash,
            status_code=status_code,
            response_body=response_body,
            created_at=now,
            expires_at=now + timedelta(hours=ttl_hours),
        )
    )
