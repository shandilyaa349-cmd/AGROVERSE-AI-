"""Reusable server-side object authorization helpers (fail-closed, non-leaking)."""

from __future__ import annotations

import uuid
from typing import Collection

from fastapi import HTTPException, status

from app.models import StoredFile


def assert_org_in(
    org_id: uuid.UUID | None,
    allowed_org_ids: Collection[uuid.UUID],
    *,
    detail: str = "Resource not found.",
) -> None:
    """Deny access with 404 when a resource's owning org is outside allowed_org_ids."""
    if org_id is None or org_id not in allowed_org_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def assert_stored_file_allowed_for_parties(
    stored: StoredFile | None,
    *,
    allowed_org_ids: Collection[uuid.UUID],
    expected_purpose: str | None = None,
    require_linked: bool = False,
    require_clean: bool = True,
    detail: str = "File not found.",
) -> StoredFile:
    """Verify a StoredFile belongs to an authorized participant org before reading/serving it."""
    if stored is None or stored.organization_id not in allowed_org_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    if expected_purpose is not None and stored.purpose != expected_purpose and not require_linked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    if require_clean and stored.quarantine_status != "clean":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File is quarantined.")
    return stored


def assert_stored_file_attachable(
    stored: StoredFile | None,
    *,
    actor_org_id: uuid.UUID,
    participant_org_ids: Collection[uuid.UUID],
    actor_role: str,
    expected_purpose: str,
    detail: str = "File not found.",
) -> StoredFile:
    """Verify a StoredFile can be attached to a thread/order by the caller.

    Non-admins must own the file; even admins may only attach files owned by
    one of the thread/order participant organizations (never a third-party tenant).
    """
    if (
        stored is None
        or stored.purpose != expected_purpose
        or stored.organization_id not in participant_org_ids
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    if actor_role != "admin" and stored.organization_id != actor_org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return stored
