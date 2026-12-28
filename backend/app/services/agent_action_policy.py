"""Shared, server-side rules for time-limited human action approvals."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException

APPROVAL_LIFETIME = timedelta(hours=24)
APPROVAL_ACTIONS = frozenset({"outreach_draft", "mcp_call", "workspace_action", "dataset_export"})


def require_approval_action(action: str) -> None:
    if action not in APPROVAL_ACTIONS:
        raise HTTPException(status_code=403, detail="This action is not eligible for approval.")


def mcp_review_destination(endpoint: str) -> str:
    """Require a reviewable destination without embedded credentials or tokens."""
    try:
        parts = urlsplit(endpoint)
        valid = (parts.scheme == "https" and parts.hostname and parts.username is None
                 and parts.password is None and not parts.query and not parts.fragment and len(endpoint) <= 500)
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, "MCP approval requires an HTTPS endpoint without credentials, query or fragment.")
    return endpoint


def approval_expires_at(row) -> datetime | None:
    created = row.created_at
    if created is None:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created + APPROVAL_LIFETIME


def approval_is_current(row, now: datetime | None = None) -> bool:
    expires = approval_expires_at(row)
    if row.action_type not in APPROVAL_ACTIONS or expires is None:
        return False
    return (now or datetime.now(timezone.utc)) < expires
