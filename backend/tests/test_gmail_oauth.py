from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.core.config import Settings
from app.security.ask_guards import VaultCryptoError
from app.services import gmail_oauth, vault


def test_gmail_refresh_uses_only_the_requested_tenant_vault_rows(monkeypatch):
    org_id = uuid.uuid4()
    rows = {
        "gmail_access_token": SimpleNamespace(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1), scopes_json=["type:oauth_access_token", "domain:gmail.googleapis.com"]),
        "gmail_refresh_token": SimpleNamespace(token="test-refresh-token", scopes_json=["type:oauth_refresh_token", "domain:gmail.googleapis.com"]),
        "gmail_client_id": SimpleNamespace(token="test-client-id", scopes_json=["type:oauth_client_id", "domain:gmail.googleapis.com"]),
        "gmail_client_secret": SimpleNamespace(token="test-client-secret", scopes_json=["type:oauth_client_secret", "domain:gmail.googleapis.com"]),
    }
    lookups = []

    def credential(_db, requested_org_id, name):
        assert requested_org_id == org_id
        lookups.append(name)
        return rows.get(name)

    monkeypatch.setattr(gmail_oauth, "_credential", credential)
    monkeypatch.setattr(gmail_oauth, "decrypt_vault_secret_value", lambda row: row.token)
    monkeypatch.setattr(gmail_oauth, "get_vault_crypto", lambda: SimpleNamespace(
        key_version="v1",
        encrypt_secret=lambda payload: "encrypted" if payload["value"] == "new-access-token" else "",
    ))
    monkeypatch.setattr(gmail_oauth.httpx, "post", lambda url, data, timeout: SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {"access_token": "new-access-token", "expires_in": 3600},
    ))

    class FakeDb:
        def flush(self):
            pass

    rows["gmail_access_token"].encrypted_payload = "expired-ciphertext"
    rows["gmail_access_token"].key_version = "v1"
    rows["gmail_access_token"].scopes_json = ["type:oauth_access_token", "domain:gmail.googleapis.com"]
    rows["gmail_access_token"].created_at = datetime.now(timezone.utc)
    rows["gmail_access_token"].expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert gmail_oauth.get_tenant_gmail_access_token(FakeDb(), organization_id=org_id) == "new-access-token"
    assert set(lookups) == set(rows)
    assert rows["gmail_access_token"].encrypted_payload == "encrypted"
    assert rows["gmail_access_token"].expires_at > datetime.now(timezone.utc)


def test_valid_gmail_access_token_skips_refresh(monkeypatch):
    org_id = uuid.uuid4()
    access = SimpleNamespace(
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        token="current-token",
        scopes_json=["type:oauth_access_token", "domain:gmail.googleapis.com"],
    )
    monkeypatch.setattr(gmail_oauth, "_credential", lambda _db, _org, name: access if name == "gmail_access_token" else None)
    monkeypatch.setattr(gmail_oauth, "decrypt_vault_secret_value", lambda row: row.token)
    monkeypatch.setattr(gmail_oauth.httpx, "post", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("unexpected refresh")))

    assert gmail_oauth.get_tenant_gmail_access_token(object(), organization_id=org_id) == "current-token"


def test_staging_vault_requires_a_dedicated_master_key(monkeypatch):
    monkeypatch.setattr(vault, "get_settings", lambda: Settings(APP_ENV="staging", VAULT_MASTER_KEY=""))
    try:
        vault.get_vault_crypto()
    except VaultCryptoError as exc:
        assert "staging and production" in str(exc)
    else:
        raise AssertionError("Staging accepted a missing Vault master key")


def test_staging_vault_rejects_jwt_key_reuse(monkeypatch):
    settings = Settings(APP_ENV="staging")
    settings.VAULT_MASTER_KEY = settings.JWT_SECRET_KEY
    monkeypatch.setattr(vault, "get_settings", lambda: settings)
    try:
        vault.get_vault_crypto()
    except VaultCryptoError as exc:
        assert "different from JWT_SECRET_KEY" in str(exc)
    else:
        raise AssertionError("Staging accepted a Vault key equal to the JWT key")


def test_verify_oauth_state_rejects_non_ascii_tokens():
    for bad in ("é.abc", "abc.é", "é.é"):
        try:
            gmail_oauth.verify_oauth_state(bad)
        except gmail_oauth.GmailOAuthError as exc:
            assert "Invalid OAuth state parameter" in str(exc)
        else:
            raise AssertionError(f"Accepted non-ASCII OAuth state token: {bad!r}")
