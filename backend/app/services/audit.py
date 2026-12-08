"""Audit logging service with automatic PII/secret redaction."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog

try:
    from app.security.logging import redact_sensitive_data
except ImportError:  # pragma: no cover
    def redact_sensitive_data(data: Any) -> Any:
        return data


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    actor_user_id: Optional[uuid.UUID] = None,
    actor_org_id: Optional[uuid.UUID] = None,
    request: Optional[Request] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> AuditLog:
    req_id = getattr(getattr(request, "state", None), "request_id", None) if request else None
    client_ip = request.client.host if (request and request.client) else None
    safe_meta = redact_sensitive_data(metadata or {})
    entry = AuditLog(
        actor_user_id=actor_user_id,
        actor_org_id=actor_org_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=req_id,
        ip_address=client_ip,
        metadata_json=safe_meta if isinstance(safe_meta, dict) else {"value": str(safe_meta)},
    )
    db.add(entry)
    return entry
