"""Regression tests for Gmail OAuth replay defense, Resend body cap, R2 TTL guard, and cutover verifier."""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import secrets
import time
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, validate_production_configuration
from app.core.database import get_admin_session
from app.main import app
from app.services import gmail_oauth
from app.services.storage import S3PrivateStorage

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def _svix_headers(secret_raw: bytes, msg_id: str, ts: str, body: bytes) -> dict[str, str]:
    signed = msg_id.encode("utf-8") + b"." + ts.encode("ascii") + b"." + body
    sig = base64.b64encode(hmac.digest(secret_raw, signed, "sha256")).decode("ascii")
    return {"svix-id": msg_id, "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}


def test_gmail_oauth_state_domain_separation_malformed_and_nonce_replay(client: TestClient) -> None:
    org_id = str(uuid.uuid4())
    nonce = secrets.token_hex(16)
    payload = {
        "org_id": org_id,
        "redirect_uri": "https://api.example.test/callback",
        "nonce": nonce,
        "exp": int(time.time()) + 300,
    }
    valid_state = gmail_oauth._sign_oauth_state(payload)
    parsed = gmail_oauth.verify_oauth_state(valid_state)
    assert parsed["nonce"] == nonce

    # Malformed base64/JSON must raise GmailOAuthError (not 500 ValueError/JSONDecodeError)
    bad_b64 = "!!!not-base64!!!"
    bad_sig = hmac.new(gmail_oauth._oauth_state_signing_key(), bad_b64.encode("ascii"), hashlib.sha256).hexdigest()
    with pytest.raises(gmail_oauth.GmailOAuthError):
        gmail_oauth.verify_oauth_state(f"{bad_b64}.{bad_sig}")

    # Missing/short nonce rejected
    short_state = gmail_oauth._sign_oauth_state({**payload, "nonce": "short"})
    with pytest.raises(gmail_oauth.GmailOAuthError):
        gmail_oauth.verify_oauth_state(short_state)

    # Raw JWT_SECRET_KEY-signed state (without domain separation label) must fail
    from app.core.config import get_settings

    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    legacy_sig = hmac.new(get_settings().JWT_SECRET_KEY.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    with pytest.raises(gmail_oauth.GmailOAuthError):
        gmail_oauth.verify_oauth_state(f"{b64}.{legacy_sig}")

    # Durable single-use nonce consumption blocks replay
    db = get_admin_session()
    try:
        gmail_oauth.consume_oauth_state_nonce(db, nonce)
        db.commit()
        with pytest.raises(gmail_oauth.GmailOAuthError, match="already been used"):
            gmail_oauth.consume_oauth_state_nonce(db, nonce)
        db.rollback()
    finally:
        db.close()

    # Callback route returns 400 on replayed state nonce (never calls token exchange)
    with patch("app.api.v1.outreach.exchange_gmail_oauth_code") as mock_exchange:
        resp = client.get(f"/api/v1/outreach/gmail/oauth/callback?code=fake&state={valid_state}")
    assert resp.status_code == 400
    assert "already been used" in resp.text
    mock_exchange.assert_not_called()


def test_resend_webhook_body_cap_signature_and_replay(client: TestClient) -> None:
    secret_raw = b"synthetic-resend-key-32-bytes!!!"
    whsec = "wh" + "sec_" + base64.b64encode(secret_raw).decode("ascii")

    with patch("app.api.v1.email.get_settings") as mock_settings:
        s = mock_settings.return_value
        s.EMAIL_WEBHOOK_SECRET = whsec
        s.MAX_UPLOAD_BYTES = 10 * 1024 * 1024

        # Oversized body (> 256 KiB) rejected with 413
        oversized = b"x" * (256 * 1024 + 1)
        resp_big = client.post("/api/v1/email/webhooks/resend", content=oversized, headers={"content-type": "application/json"})
        assert resp_big.status_code == 413

        # Missing signature rejected with 401
        body = json.dumps({"type": "email.bounced", "data": {"to": ["bounce-test@synthetic.example"]}}).encode("utf-8")
        assert client.post("/api/v1/email/webhooks/resend", content=body).status_code == 401

        # Valid signed event accepted (202), exact replay deduplicated
        msg_id = f"msg_{uuid.uuid4().hex}"
        ts = str(int(time.time()))
        hdrs = _svix_headers(secret_raw, msg_id, ts, body)
        first = client.post("/api/v1/email/webhooks/resend", content=body, headers=hdrs)
        assert first.status_code == 202, first.text
        assert first.json().get("duplicate") is None

        second = client.post("/api/v1/email/webhooks/resend", content=body, headers=hdrs)
        assert second.status_code == 202, second.text
        assert second.json().get("duplicate") is True


def test_storage_ttl_prod_guard_and_presigned_attachment_header() -> None:
    base_kwargs = dict(
        APP_ENV="production",
        DEBUG=False,
        DEMO_SEED_PASSWORD="",
        JWT_SECRET_KEY="a" * 48,
        VAULT_MASTER_KEY="b" * 48,
        FRONTEND_URL="https://app.agroverse-test.com",
        CORS_ORIGINS="https://app.agroverse-test.com",
        DATABASE_URL="postgresql+psycopg2://agroverse:pw@db.agroverse-test.com/agroverse",
        DATABASE_ADMIN_URL="postgresql+psycopg2://agro_admin:pw@db.agroverse-test.com/agroverse",
        REDIS_URL="rediss://default:pw@redis.upstash.io:6379",
        STORAGE_BACKEND="r2",
        S3_BUCKET_NAME="agroverse-prod-bucket",
        S3_ACCESS_KEY_ID="ak_test",
        S3_SECRET_ACCESS_KEY="sk_test",
        EMAIL_BACKEND="resend",
        RESEND_API_KEY="re_test_key",
        EMAIL_FROM="no-reply@agroverse-test.com",
        EMAIL_DOMAIN_VERIFIED=True,
        EMAIL_WEBHOOK_SECRET="wh" + "sec_" + "A" * 32,
        EMAIL_UNSUBSCRIBE_URL="https://app.agroverse-test.com/privacy",
        TURNSTILE_SITE_KEY="site_key",
        TURNSTILE_SECRET_KEY="secret_key",
        TURNSTILE_ENFORCE=True,
        AI_PROVIDER="openai_compatible",
        AI_ALLOW_DETERMINISTIC_FALLBACK=False,
        OPENAI_COMPAT_BASE_URL="https://api.groq.com/openai/v1",
        OPENAI_COMPAT_MODEL="openai/gpt-oss-120b",
        OPENAI_COMPAT_API_KEY="gsk_test",
    )
    with pytest.raises(RuntimeError, match="S3_PRESIGNED_URL_TTL_SECONDS"):
        validate_production_configuration(Settings(**base_kwargs, S3_PRESIGNED_URL_TTL_SECONDS=301))
    with pytest.raises(RuntimeError, match="DOWNLOAD_TOKEN_EXPIRE_SECONDS"):
        validate_production_configuration(Settings(**base_kwargs, DOWNLOAD_TOKEN_EXPIRE_SECONDS=301))

    # Presigned URL caps TTL at 300s and forces ResponseContentDisposition=attachment
    storage = S3PrivateStorage.__new__(S3PrivateStorage)
    storage.bucket = "agroverse-private-test"
    storage.presigned_ttl = 300
    storage.client = MagicMock()
    storage.client.generate_presigned_url.return_value = "https://r2.example.invalid/signed"

    url = storage.create_presigned_download_url(storage_key="private/org/doc/a.pdf", expires_seconds=9999)
    assert url == "https://r2.example.invalid/signed"
    storage.client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "agroverse-private-test",
            "Key": "private/org/doc/a.pdf",
            "ResponseContentDisposition": "attachment",
        },
        ExpiresIn=300,
    )


def test_verify_cutover_flags_development_and_passes_production() -> None:
    spec = importlib.util.spec_from_file_location("verify_cutover", REPO_ROOT / "scripts" / "verify_cutover.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["verify_cutover"] = mod
    spec.loader.exec_module(mod)

    def dev_fetcher(url: str):
        if url.endswith("/health"):
            return 200, {}, '{"status":"ok","environment":"development"}'
        if url.endswith("/docs") or url.endswith("/openapi.json"):
            return 200, {}, "{}"
        if url.endswith("/ready"):
            return 503, {}, "{}"
        if url.endswith("/api/v1/status"):
            return 404, {}, ""
        return 404, {}, ""

    dev_results = mod.verify_api("https://legacy.example.invalid", fetcher=dev_fetcher)
    assert all(not r.passed for r in dev_results)

    def prod_fetcher(url: str):
        if url.endswith("/health"):
            return 200, {}, '{"status":"ok","environment":"production"}'
        if url.endswith("/ready"):
            return 200, {}, '{"status":"ready"}'
        if url.endswith("/docs") or url.endswith("/openapi.json"):
            return 404, {}, ""
        if url.endswith("/api/v1/status"):
            return 200, {}, '{"status":"operational"}'
        return 401, {}, ""

    prod_results = mod.verify_api("https://prod.example.invalid", fetcher=prod_fetcher)
    assert all(r.passed for r in prod_results)
