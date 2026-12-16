"""Google Drive read/export client for `google-workspace-optional` integration."""

from __future__ import annotations

import time
import uuid
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models import (
    IntegrationCatalog,
    IntegrationCredential,
    IntegrationGrant,
    IntegrationInstance,
    IntegrationUsage,
)
from app.services.vault import decrypt_vault_secret_value
from app.trade_ai.ask.integrations import integrations_feature_enabled

_DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"

_SUPPORTED_MIME_EXPORTS: dict[str, tuple[str, str, str]] = {
    "application/vnd.google-apps.document": (
        "application/pdf",
        ".pdf",
        "application/pdf",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "text/csv",
        ".csv",
        "text/csv",
    ),
}

_BINARY_ALLOWED_MIMES: dict[str, str] = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/csv": ".csv",
    "text/plain": ".txt",
}


class GoogleDriveError(RuntimeError):
    """Raised when Google Drive credentials are missing or upstream rejects the request."""


def _require_drive_instance_and_token(db: Session, org_id: uuid.UUID) -> tuple[IntegrationInstance, str]:
    if not integrations_feature_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Optional integrations are disabled (ASK_OPTIONAL_INTEGRATIONS_ENABLED=false).",
        )

    row = (
        db.query(IntegrationInstance, IntegrationCatalog)
        .join(IntegrationCatalog, IntegrationInstance.catalog_id == IntegrationCatalog.id)
        .filter(
            IntegrationInstance.organization_id == org_id,
            IntegrationCatalog.slug == "google-workspace-optional",
            IntegrationInstance.is_enabled.is_(True),
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Install and enable 'google-workspace-optional' in Settings & Integrations first.",
        )

    inst, _ = row
    grant = (
        db.query(IntegrationGrant)
        .filter(
            IntegrationGrant.instance_id == inst.id,
            IntegrationGrant.organization_id == org_id,
            IntegrationGrant.revoked_at.is_(None),
        )
        .order_by(desc(IntegrationGrant.created_at))
        .first()
    )
    if grant is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active grant required for Google Workspace integration.",
        )

    cred = (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.organization_id == org_id,
            IntegrationCredential.instance_id == inst.id,
        )
        .order_by(desc(IntegrationCredential.created_at))
        .first()
    )
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configure a Google OAuth token in Settings -> google-workspace-optional before browsing Drive.",
        )
    token = decrypt_vault_secret_value(cred).strip()
    if not token:
        raise HTTPException(status_code=409, detail="Google Workspace Vault credential is empty.")
    return inst, token


def list_drive_files(
    db: Session,
    *,
    org_id: uuid.UUID,
    query: str = "",
    limit: int = 20,
) -> list[dict[str, Any]]:
    """List readable documents/sheets from the tenant's authorized Google Drive."""
    inst, token = _require_drive_instance_and_token(db, org_id)
    mime_filters = [
        f"mimeType='{m}'"
        for m in (*_SUPPORTED_MIME_EXPORTS.keys(), *_BINARY_ALLOWED_MIMES.keys())
    ]
    q_parts = ["trashed = false", f"({' or '.join(mime_filters)})"]
    cleaned = query.strip().replace("'", "\\'")
    if cleaned:
        q_parts.append(f"name contains '{cleaned}'")

    started = time.monotonic()
    try:
        resp = httpx.get(
            _DRIVE_FILES_URL,
            headers={"Authorization": f"Bearer {token}"},
            params={
                "q": " and ".join(q_parts),
                "pageSize": min(max(1, limit), 50),
                "fields": "files(id,name,mimeType,size,modifiedTime,webViewLink)",
                "orderBy": "modifiedTime desc",
            },
            timeout=12.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        duration_ms = int((time.monotonic() - started) * 1000)
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name="google-workspace-optional:list_files",
                status="ok",
                duration_ms=duration_ms,
                tokens_or_units=1,
            )
        )
        db.commit()
    except (httpx.HTTPError, ValueError) as exc:
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name="google-workspace-optional:list_files",
                status="error",
                duration_ms=int((time.monotonic() - started) * 1000),
                tokens_or_units=1,
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Drive listing failed ({type(exc).__name__}).",
        ) from exc

    files = payload.get("files", []) if isinstance(payload, dict) else []
    return [
        {
            "id": str(f.get("id")),
            "name": str(f.get("name") or "untitled"),
            "mime_type": str(f.get("mimeType") or ""),
            "size_bytes": int(f["size"]) if str(f.get("size") or "").isdigit() else None,
            "modified_time": f.get("modifiedTime"),
            "web_view_link": f.get("webViewLink"),
        }
        for f in files
        if isinstance(f, dict) and f.get("id")
    ]


def download_drive_file_for_ask(
    db: Session,
    *,
    org_id: uuid.UUID,
    file_id: str,
    max_bytes: int,
) -> tuple[str, str, bytes]:
    """Download or export one Google Drive document/sheet bounded by max_bytes."""
    clean_id = file_id.strip()
    if not clean_id or "/" in clean_id or ".." in clean_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid Google Drive file ID.")

    inst, token = _require_drive_instance_and_token(db, org_id)
    headers = {"Authorization": f"Bearer {token}"}
    started = time.monotonic()

    try:
        meta_resp = httpx.get(
            f"{_DRIVE_FILES_URL}/{clean_id}",
            headers=headers,
            params={"fields": "id,name,mimeType,size"},
            timeout=10.0,
        )
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        raw_name = str(meta.get("name") or f"drive-{clean_id[:8]}")
        mime = str(meta.get("mimeType") or "")

        if mime in _SUPPORTED_MIME_EXPORTS:
            export_mime, ext, resolved_ct = _SUPPORTED_MIME_EXPORTS[mime]
            filename = raw_name if raw_name.lower().endswith(ext) else f"{raw_name}{ext}"
            dl_resp = httpx.get(
                f"{_DRIVE_FILES_URL}/{clean_id}/export",
                headers=headers,
                params={"mimeType": export_mime},
                timeout=20.0,
            )
            dl_resp.raise_for_status()
            data = dl_resp.content
        elif mime in _BINARY_ALLOWED_MIMES:
            ext = _BINARY_ALLOWED_MIMES[mime]
            filename = raw_name if raw_name.lower().endswith(ext) else f"{raw_name}{ext}"
            resolved_ct = mime
            dl_resp = httpx.get(
                f"{_DRIVE_FILES_URL}/{clean_id}",
                headers=headers,
                params={"alt": "media"},
                timeout=20.0,
            )
            dl_resp.raise_for_status()
            data = dl_resp.content
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported Google Drive MIME type '{mime}'. Only Google Docs, Sheets, PDF, DOCX, XLSX, CSV, and TXT are supported.",
            )
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Exported Google Drive document exceeds the upload size limit.",
            )
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name="google-workspace-optional:read_export",
                status="ok",
                duration_ms=int((time.monotonic() - started) * 1000),
                tokens_or_units=1,
            )
        )
        db.commit()
        return filename, resolved_ct, data
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name="google-workspace-optional:read_export",
                status="error",
                duration_ms=int((time.monotonic() - started) * 1000),
                tokens_or_units=1,
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Drive download/export failed ({type(exc).__name__}).",
        ) from exc
