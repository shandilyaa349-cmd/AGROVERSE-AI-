"""Tenant-scoped Gmail OAuth access token resolution and refresh."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from app.models import IntegrationCredential
from app.services.vault import decrypt_vault_secret_value, get_vault_crypto, store_vault_secret

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_TOKEN_SAFETY_WINDOW = timedelta(seconds=60)
_CREDENTIAL_TYPES = {
    "gmail_access_token": "oauth_access_token",
    "gmail_refresh_token": "oauth_refresh_token",
    "gmail_client_id": "oauth_client_id",
    "gmail_client_secret": "oauth_client_secret",
}


class GmailOAuthError(RuntimeError):
    """A tenant Gmail OAuth credential is absent, expired, or rejected."""


def _credential(db: Session, org_id: uuid.UUID, name: str) -> IntegrationCredential | None:
    return (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.organization_id == org_id,
            IntegrationCredential.credential_ref_name == name,
        )
        .order_by(IntegrationCredential.created_at.desc())
        .first()
    )


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _has_gmail_scope(credential: IntegrationCredential | None, name: str) -> bool:
    scopes = set(getattr(credential, "scopes_json", []) or [])
    return (
        credential is not None
        and f"type:{_CREDENTIAL_TYPES[name]}" in scopes
        and "domain:gmail.googleapis.com" in scopes
    )


def _save_access_token(
    db: Session,
    *,
    org_id: uuid.UUID,
    credential: IntegrationCredential | None,
    token: str,
    expires_at: datetime,
) -> None:
    if credential is None:
        credential = store_vault_secret(
            db,
            organization_id=org_id,
            name="gmail_access_token",
            secret_value=token,
            domain_scope="gmail.googleapis.com",
            secret_type="oauth_access_token",
        )
    else:
        crypto = get_vault_crypto()
        credential.encrypted_payload = crypto.encrypt_secret({
            "value": token,
            "domain_scope": "gmail.googleapis.com",
            "secret_type": "oauth_access_token",
            "preview": "***",
        })
        credential.key_version = crypto.key_version
        credential.scopes_json = ["type:oauth_access_token", "domain:gmail.googleapis.com"]
    credential.expires_at = expires_at


def get_tenant_gmail_access_token(db: Session, *, organization_id: uuid.UUID) -> str:
    """Return a valid tenant-specific access token, refreshing from encrypted OAuth data."""
    now = datetime.now(timezone.utc)
    access_credential = _credential(db, organization_id, "gmail_access_token")
    if access_credential and not _has_gmail_scope(access_credential, "gmail_access_token"):
        raise GmailOAuthError("Tenant Gmail access credential is missing its required type/domain scope")
    expires = _utc(access_credential.expires_at) if access_credential else None
    if access_credential and expires and expires > now + _TOKEN_SAFETY_WINDOW:
        return decrypt_vault_secret_value(access_credential)

    refresh_credential = _credential(db, organization_id, "gmail_refresh_token")
    client_id_credential = _credential(db, organization_id, "gmail_client_id")
    client_secret_credential = _credential(db, organization_id, "gmail_client_secret")
    if not (refresh_credential and client_id_credential and client_secret_credential):
        raise GmailOAuthError("Tenant Gmail OAuth credentials are not configured")
    for name, credential in (
        ("gmail_refresh_token", refresh_credential),
        ("gmail_client_id", client_id_credential),
        ("gmail_client_secret", client_secret_credential),
    ):
        if not _has_gmail_scope(credential, name):
            raise GmailOAuthError(f"Tenant Gmail OAuth credential {name} is missing its required type/domain scope")

    form = {
        "grant_type": "refresh_token",
        "refresh_token": decrypt_vault_secret_value(refresh_credential),
        "client_id": decrypt_vault_secret_value(client_id_credential),
        "client_secret": decrypt_vault_secret_value(client_secret_credential),
    }
    try:
        response = httpx.post(_TOKEN_URL, data=form, timeout=10.0)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GmailOAuthError(f"Google OAuth token refresh failed ({type(exc).__name__})") from exc
    token = payload.get("access_token") if isinstance(payload, dict) else None
    expires_in = payload.get("expires_in") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token.strip() or not isinstance(expires_in, int) or expires_in <= 0:
        raise GmailOAuthError("Google OAuth returned an invalid access token response")
    _save_access_token(
        db,
        org_id=organization_id,
        credential=access_credential,
        token=token,
        expires_at=now + timedelta(seconds=expires_in),
    )
    db.flush()
    return token
