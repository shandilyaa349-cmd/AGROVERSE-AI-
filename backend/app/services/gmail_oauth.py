"""Tenant-scoped Gmail OAuth access token resolution and refresh."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import IntegrationCredential
from app.services.vault import decrypt_vault_secret_value, get_vault_crypto, store_vault_secret

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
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


def _upsert_gmail_secret(
    db: Session,
    *,
    org_id: uuid.UUID,
    name: str,
    secret_value: str,
    expires_at: datetime | None = None,
) -> IntegrationCredential:
    existing = _credential(db, org_id, name)
    secret_type = _CREDENTIAL_TYPES[name]
    if existing is None:
        row = store_vault_secret(
            db,
            organization_id=org_id,
            name=name,
            secret_value=secret_value,
            domain_scope="gmail.googleapis.com",
            secret_type=secret_type,
        )
    else:
        crypto = get_vault_crypto()
        existing.encrypted_payload = crypto.encrypt_secret({
            "value": secret_value,
            "domain_scope": "gmail.googleapis.com",
            "secret_type": secret_type,
            "preview": "***",
        })
        existing.key_version = crypto.key_version
        existing.scopes_json = [f"type:{secret_type}", "domain:gmail.googleapis.com"]
        existing.rotated_at = datetime.now(timezone.utc)
        row = existing
    if expires_at is not None:
        row.expires_at = expires_at
    return row


def save_gmail_vault_credentials(
    db: Session,
    *,
    organization_id: uuid.UUID,
    client_id: str | None = None,
    client_secret: str | None = None,
    refresh_token: str | None = None,
    access_token: str | None = None,
    expires_in_seconds: int = 3600,
) -> dict[str, object]:
    """Encrypt and store tenant Gmail OAuth fields scoped to gmail.googleapis.com."""
    now = datetime.now(timezone.utc)
    if client_id and client_id.strip():
        _upsert_gmail_secret(db, org_id=organization_id, name="gmail_client_id", secret_value=client_id.strip())
    if client_secret and client_secret.strip():
        _upsert_gmail_secret(db, org_id=organization_id, name="gmail_client_secret", secret_value=client_secret.strip())
    if refresh_token and refresh_token.strip():
        _upsert_gmail_secret(db, org_id=organization_id, name="gmail_refresh_token", secret_value=refresh_token.strip())
    if access_token and access_token.strip():
        _upsert_gmail_secret(
            db,
            org_id=organization_id,
            name="gmail_access_token",
            secret_value=access_token.strip(),
            expires_at=now + timedelta(seconds=expires_in_seconds),
        )
    db.flush()
    return get_gmail_connection_status(db, organization_id=organization_id)


def get_gmail_connection_status(db: Session, *, organization_id: uuid.UUID) -> dict[str, object]:
    """Return non-secret Gmail OAuth readiness for an organization."""
    access = _credential(db, organization_id, "gmail_access_token")
    refresh = _credential(db, organization_id, "gmail_refresh_token")
    client_id = _credential(db, organization_id, "gmail_client_id")
    client_secret = _credential(db, organization_id, "gmail_client_secret")

    has_access = _has_gmail_scope(access, "gmail_access_token")
    has_refresh = _has_gmail_scope(refresh, "gmail_refresh_token")
    has_client = _has_gmail_scope(client_id, "gmail_client_id") and _has_gmail_scope(client_secret, "gmail_client_secret")
    expires_at = _utc(access.expires_at) if access else None
    now = datetime.now(timezone.utc)
    access_fresh = bool(has_access and (expires_at is None or expires_at > now + _TOKEN_SAFETY_WINDOW))
    connected = bool((has_refresh and has_client) or access_fresh)
    mode = (
        "oauth_refresh_ready"
        if (has_refresh and has_client)
        else ("access_token_only" if access_fresh else ("client_configured" if has_client else "not_configured"))
    )
    return {
        "connected": connected,
        "has_access_token": access_fresh,
        "has_refresh_token": has_refresh,
        "has_client_credentials": has_client,
        "expires_at": expires_at,
        "mode": mode,
    }


def disconnect_gmail_credentials(db: Session, *, organization_id: uuid.UUID) -> int:
    """Delete org-scoped Gmail OAuth secrets from Vault."""
    deleted = (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.organization_id == organization_id,
            IntegrationCredential.credential_ref_name.in_(tuple(_CREDENTIAL_TYPES.keys())),
        )
        .delete(synchronize_session=False)
    )
    db.flush()
    return int(deleted or 0)


def _oauth_state_signing_key() -> bytes:
    """Derive a domain-separated HMAC key so JWT_SECRET_KEY is not reused directly."""
    master = get_settings().JWT_SECRET_KEY.encode("utf-8")
    return hmac.new(master, b"agroverse:gmail_oauth_state:v1", hashlib.sha256).digest()


def _sign_oauth_state(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_oauth_state_signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_oauth_state(token: str) -> dict[str, object]:
    if not token or "." not in token:
        raise GmailOAuthError("Invalid OAuth state parameter")
    b64, sig = token.rsplit(".", 1)
    try:
        b64_bytes = b64.encode("ascii")
        sig_bytes = sig.encode("ascii")
    except UnicodeEncodeError as exc:
        raise GmailOAuthError("Invalid OAuth state parameter") from exc
    expected = hmac.new(_oauth_state_signing_key(), b64_bytes, hashlib.sha256).hexdigest().encode("ascii")
    if not hmac.compare_digest(sig_bytes, expected):
        raise GmailOAuthError("OAuth state signature verification failed")
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("state payload must be an object")
        exp = int(data.get("exp", 0))
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError) as exc:
        raise GmailOAuthError("Invalid OAuth state parameter") from exc
    if exp < int(time.time()):
        raise GmailOAuthError("OAuth state has expired")
    nonce = data.get("nonce")
    if not isinstance(nonce, str) or len(nonce) < 16:
        raise GmailOAuthError("Invalid OAuth state parameter")
    return data


def consume_oauth_state_nonce(db: Session, nonce: str) -> None:
    """Atomically claim an OAuth state nonce once to block replay attacks."""
    # Domain-separated keyed PBKDF2-SHA256 prevents offline precomputation and
    # keeps receipt deduplication deterministic for ON CONFLICT checks.
    digest = hashlib.pbkdf2_hmac(
        "sha256", nonce.encode("utf-8"), _oauth_state_signing_key(), 100_000
    ).hex()
    claimed = db.execute(
        text(
            """
            INSERT INTO webhook_receipts (provider, event_hash)
            VALUES ('gmail_oauth', :digest)
            ON CONFLICT (provider, event_hash) DO NOTHING
            RETURNING event_hash
            """
        ),
        {"digest": digest},
    ).scalar_one_or_none()
    if claimed is None:
        raise GmailOAuthError("OAuth state has already been used.")


def build_gmail_oauth_authorize_url(
    db: Session,
    *,
    organization_id: uuid.UUID,
    redirect_uri: str,
) -> str:
    """Build a Google OAuth 2.0 authorization URL using tenant Vault client_id."""
    client_id_cred = _credential(db, organization_id, "gmail_client_id")
    if not _has_gmail_scope(client_id_cred, "gmail_client_id"):
        raise GmailOAuthError("Save Gmail OAuth Client ID and Client Secret first before launching OAuth consent.")
    client_id = decrypt_vault_secret_value(client_id_cred)
    state = _sign_oauth_state(
        {
            "org_id": str(organization_id),
            "redirect_uri": redirect_uri,
            "nonce": secrets.token_hex(8),
            "exp": int(time.time()) + 600,
        }
    )
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": _GMAIL_COMPOSE_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{_AUTH_URL}?{params}"


def exchange_gmail_oauth_code(
    db: Session,
    *,
    organization_id: uuid.UUID,
    code: str,
    redirect_uri: str,
) -> dict[str, object]:
    """Exchange Google authorization code for refresh/access tokens and save encrypted in Vault."""
    client_id_cred = _credential(db, organization_id, "gmail_client_id")
    client_secret_cred = _credential(db, organization_id, "gmail_client_secret")
    if not (_has_gmail_scope(client_id_cred, "gmail_client_id") and _has_gmail_scope(client_secret_cred, "gmail_client_secret")):
        raise GmailOAuthError("Gmail OAuth Client ID and Client Secret must be configured in Vault.")
    form = {
        "grant_type": "authorization_code",
        "code": code.strip(),
        "redirect_uri": redirect_uri,
        "client_id": decrypt_vault_secret_value(client_id_cred),
        "client_secret": decrypt_vault_secret_value(client_secret_cred),
    }
    try:
        response = httpx.post(_TOKEN_URL, data=form, timeout=10.0)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GmailOAuthError(f"Google OAuth authorization code exchange failed ({type(exc).__name__})") from exc
    access_token = payload.get("access_token") if isinstance(payload, dict) else None
    refresh_token = payload.get("refresh_token") if isinstance(payload, dict) else None
    expires_in = int(payload.get("expires_in") or 3600) if isinstance(payload, dict) else 3600
    if not isinstance(access_token, str) or not access_token.strip():
        raise GmailOAuthError("Google OAuth exchange returned no access_token")
    return save_gmail_vault_credentials(
        db,
        organization_id=organization_id,
        refresh_token=refresh_token if isinstance(refresh_token, str) else None,
        access_token=access_token,
        expires_in_seconds=max(60, min(86400, expires_in)),
    )
