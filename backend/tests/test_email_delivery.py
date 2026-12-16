import asyncio
import base64
import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.api.v1 import email as email_api
from app.core.config import get_settings
from app.services.email import UnavailableEmailAdapter, get_email_adapter, get_email_status


def _clear_settings() -> None:
    get_settings.cache_clear()


def test_development_email_uses_local_test_inbox(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EMAIL_BACKEND", "local_inbox")
    _clear_settings()
    try:
        status = get_email_status()
        assert status["mode"] == "local_test_inbox"
        assert status["send_ready"] is True
        assert status["local_inbox_enabled"] is True
    finally:
        _clear_settings()


def test_production_local_inbox_fails_closed(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_BACKEND", "local_inbox")
    _clear_settings()
    try:
        status = get_email_status()
        adapter = get_email_adapter()
        result = adapter.send_transactional(
            to_email="buyer@example.com",
            subject="Test",
            text_body="Test",
        )
        assert status["send_ready"] is False
        assert isinstance(adapter, UnavailableEmailAdapter)
        assert result.status == "failed"
        assert "local test inbox" in (result.error or "")
    finally:
        _clear_settings()


def test_resend_readiness_rejects_non_provider_webhook_secret(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_BACKEND", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "notifications@agroverse.com")
    monkeypatch.setenv("EMAIL_DOMAIN_VERIFIED", "true")
    monkeypatch.setenv("EMAIL_WEBHOOK_SECRET", "random-shared-secret")
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_URL", "https://agroverse.com/unsubscribe")
    _clear_settings()
    try:
        status = get_email_status()
        assert status["send_ready"] is False
        assert status["webhook_configured"] is False
        assert "valid Resend signing secret" in str(status["reason"])
    finally:
        _clear_settings()


def test_resend_requires_provider_safety_configuration(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_BACKEND", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "notifications@agroverse.example")
    monkeypatch.setenv("EMAIL_DOMAIN_VERIFIED", "true")
    monkeypatch.setenv("EMAIL_WEBHOOK_SECRET", "webhook-test")
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_URL", "https://agroverse.example/unsubscribe")
    _clear_settings()
    try:
        status = get_email_status()
        assert status["send_ready"] is False
        assert "real verified sending domain" in str(status["reason"])
    finally:
        _clear_settings()


def test_resend_webhook_records_suppression(monkeypatch) -> None:
    calls = []

    class FakeDb:
        def commit(self):
            pass

        def close(self):
            pass

    signing_key = b"test-signing-key"
    webhook_secret = "whsec_" + base64.b64encode(signing_key).decode()
    monkeypatch.setattr(
        email_api,
        "get_settings",
        lambda: SimpleNamespace(EMAIL_WEBHOOK_SECRET=webhook_secret, MAX_UPLOAD_BYTES=1024),
    )
    monkeypatch.setattr(email_api, "get_admin_session", lambda: FakeDb())
    monkeypatch.setattr(email_api, "_claim_webhook_event", lambda db, message_id: True)
    monkeypatch.setattr(
        email_api,
        "record_email_suppression",
        lambda db, **kwargs: calls.append(kwargs),
    )

    app = FastAPI()
    app.include_router(email_api.router, prefix="/api/v1")
    body = json.dumps(
        {"id": "evt_123", "type": "email.bounced", "data": {"to": ["Buyer@Example.com"]}},
        separators=(",", ":"),
    ).encode()
    timestamp = str(int(time.time()))
    message = b"msg_123." + timestamp.encode() + b"." + body
    signature = base64.b64encode(hmac.new(signing_key, message, hashlib.sha256).digest()).decode()
    headers = {
        "svix-id": "msg_123",
        "svix-timestamp": timestamp,
        "svix-signature": f"v1,{signature}",
        "content-type": "application/json",
    }
    response = TestClient(app).post("/api/v1/email/webhooks/resend", content=body, headers=headers)

    assert response.status_code == 202
    assert response.json() == {"accepted": True, "suppressed": 1, "event_type": "email.bounced"}
    assert calls[0]["email"] == "buyer@example.com"
    assert calls[0]["reason"] == "bounce"


def test_resend_webhook_rejects_tampered_payload_and_stale_timestamp(monkeypatch) -> None:
    signing_key = b"test-signing-key"
    webhook_secret = "whsec_" + base64.b64encode(signing_key).decode()
    monkeypatch.setattr(
        email_api,
        "get_settings",
        lambda: SimpleNamespace(EMAIL_WEBHOOK_SECRET=webhook_secret, MAX_UPLOAD_BYTES=1024),
    )
    monkeypatch.setattr(email_api, "get_admin_session", lambda: pytest.fail("unverified webhook reached database"))
    app = FastAPI()
    app.include_router(email_api.router, prefix="/api/v1")
    client = TestClient(app)
    body = b'{"type":"email.bounced","data":{"email":"buyer@example.com"}}'
    timestamp = str(int(time.time()))
    message = b"msg_123." + timestamp.encode() + b"." + body
    signature = base64.b64encode(hmac.new(signing_key, message, hashlib.sha256).digest()).decode()
    headers = {"svix-id": "msg_123", "svix-timestamp": timestamp, "svix-signature": f"v1,{signature}"}

    tampered = client.post("/api/v1/email/webhooks/resend", content=body + b" ", headers=headers)
    stale_timestamp = str(int(time.time()) - 600)
    stale_message = b"msg_123." + stale_timestamp.encode() + b"." + body
    stale_signature = base64.b64encode(
        hmac.new(signing_key, stale_message, hashlib.sha256).digest()
    ).decode()
    stale = {
        **headers,
        "svix-timestamp": stale_timestamp,
        "svix-signature": f"v1,{stale_signature}",
    }
    stale_response = client.post("/api/v1/email/webhooks/resend", content=body, headers=stale)

    assert tampered.status_code == 401
    assert stale_response.status_code == 401


def test_resend_webhook_parses_only_after_signature_verification(monkeypatch) -> None:
    signing_key = b"test-signing-key"
    webhook_secret = "whsec_" + base64.b64encode(signing_key).decode()
    monkeypatch.setattr(
        email_api,
        "get_settings",
        lambda: SimpleNamespace(EMAIL_WEBHOOK_SECRET=webhook_secret, MAX_UPLOAD_BYTES=1024),
    )
    app = FastAPI()
    app.include_router(email_api.router, prefix="/api/v1")
    client = TestClient(app)
    body = b"not-json"
    timestamp = str(int(time.time()))
    signed_content = b"msg_123." + timestamp.encode() + b"." + body
    signature = base64.b64encode(hmac.new(signing_key, signed_content, hashlib.sha256).digest()).decode()

    response = client.post(
        "/api/v1/email/webhooks/resend",
        content=body,
        headers={
            "svix-id": "msg_123",
            "svix-timestamp": timestamp,
            "svix-signature": f"v1,{signature}",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid webhook JSON."


def test_resend_webhook_rejects_oversized_body_before_signature_check(monkeypatch) -> None:
    monkeypatch.setattr(
        email_api,
        "get_settings",
        lambda: SimpleNamespace(EMAIL_WEBHOOK_SECRET="whsec_dGVzdA==", MAX_UPLOAD_BYTES=8),
    )
    app = FastAPI()
    app.include_router(email_api.router, prefix="/api/v1")

    response = TestClient(app).post("/api/v1/email/webhooks/resend", content=b"123456789")

    assert response.status_code == 413


def test_resend_body_stream_enforces_limit_without_content_length() -> None:
    chunks = [b"12345", b"67890", b""]

    async def receive() -> dict[str, object]:
        chunk = chunks.pop(0)
        return {"type": "http.request", "body": chunk, "more_body": bool(chunk)}

    request = Request({"type": "http", "method": "POST", "path": "/", "headers": []}, receive=receive)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(email_api._read_request_body_limited(request, 8))

    assert exc_info.value.status_code == 413
