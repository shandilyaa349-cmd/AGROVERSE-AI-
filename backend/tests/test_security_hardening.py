"""Regression tests for session revocation, private data and request boundaries."""

import base64
import hmac
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.security.body_limit import RequestBodyLimitMiddleware
from app.security.middleware import client_identity_from_request
from app.security.rate_limit import route_bucket_for_path
from app.security.sanitization import UploadValidationError, validate_upload


@pytest.fixture(autouse=True)
def reset_local_security_limits():
    """Keep local limiter state independent of other integration test modules."""
    runtime = app.state.security_runtime
    runtime.rate_limiter.reset()
    runtime.turnstile.clear_replay_cache()
    yield
    runtime.rate_limiter.reset()
    runtime.turnstile.clear_replay_cache()


def register(client: TestClient) -> dict:
    suffix = uuid.uuid4().hex
    response = client.post("/api/v1/auth/register", json={
        "email": f"security-{suffix}@example.com", "password": "SyntheticPass!2048",
        "full_name": "Synthetic User", "org_name": f"Synthetic {suffix}",
        "org_type": "buyer", "country_code": "IN",
    })
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_logout_revokes_access_after_rotation_without_revoking_other_sessions() -> None:
    with TestClient(app) as client:
        first = register(client)
        second = client.post("/api/v1/auth/login", json={
            "email": first["user"]["email"], "password": "SyntheticPass!2048",
        })
        assert second.status_code == 200
        rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
        assert rotated.status_code == 200
        access = rotated.json()["access_token"]
        assert client.get("/api/v1/auth/me", headers=bearer(access)).status_code == 200
        assert client.post("/api/v1/auth/logout", headers=bearer(access), json={}).status_code == 200
        assert client.get("/api/v1/auth/me", headers=bearer(access)).status_code == 401
        assert client.get("/api/v1/auth/me", headers=bearer(first["access_token"])).status_code == 401
        assert client.get("/api/v1/auth/me", headers=bearer(second.json()["access_token"])).status_code == 200


def test_refresh_reuse_revokes_only_its_session() -> None:
    with TestClient(app) as client:
        first = register(client)
        rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
        assert rotated.status_code == 200
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401
        assert client.get("/api/v1/auth/me", headers=bearer(rotated.json()["access_token"])).status_code == 401


def test_private_requests_are_scoped_and_deletion_revokes_sessions() -> None:
    with TestClient(app) as client:
        first, other = register(client), register(client)
        response = client.post("/api/v1/privacy/requests", headers=bearer(first["access_token"]),
                               json={"request_type": "export"})
        assert response.status_code == 201
        response = client.get("/api/v1/privacy/requests", headers=bearer(other["access_token"]))
        assert response.status_code == 200 and response.json() == []
        response = client.post("/api/v1/privacy/requests", headers=bearer(first["access_token"]),
                               json={"request_type": "deletion"})
        assert response.status_code == 403
        response = client.post("/api/v1/privacy/requests", headers=bearer(first["access_token"]),
                               json={"request_type": "deletion", "password": "SyntheticPass!2048"})
        assert response.status_code == 201
        assert client.get("/api/v1/auth/me", headers=bearer(first["access_token"])).status_code == 401


def test_body_limit_rejects_declared_and_streamed_requests() -> None:
    api = FastAPI()

    @api.post("/")
    def accept() -> dict:
        return {"ok": True}

    api.add_middleware(RequestBodyLimitMiddleware, max_upload_bytes=32, max_json_bytes=16)
    with TestClient(api) as client:
        assert client.post("/", content=b"x" * 17).status_code == 413
        assert client.post("/", content=iter([b"x" * 8, b"x" * 9])).status_code == 413
        assert client.post("/", content=b"ok").status_code == 200


def test_upload_mime_must_match_extension_and_auth_routes_are_limited() -> None:
    try:
        validate_upload(filename="example.pdf", content_type="image/png", data=b"%PDF-1.7 sample")
    except UploadValidationError as exc:
        assert exc.code == "disallowed_mime"
    else:
        raise AssertionError("Mismatched MIME must be rejected")
    assert route_bucket_for_path("/api/v1/auth/verify-email/request", "POST") == "verification_request"
    assert route_bucket_for_path("/api/v1/auth/refresh", "POST") == "login"


def test_ssrf_rejects_transition_addresses_and_malformed_ports() -> None:
    for url in ("http://[64:ff9b::7f00:1]/", "http://[2002:7f00:1::]/",
                "http://[::ffff:127.0.0.1]/", "http://example.com:invalid/", "http://example.com:0/"):
        try:
            validate_public_url(url, resolver=lambda *_: ["93.184.216.34"])
        except SSRFBlockedError:
            continue
        raise AssertionError(f"Unsafe URL accepted: {url}")


def test_public_auth_rate_limits_use_ip_even_with_a_bearer_header() -> None:
    request = SimpleNamespace(url=SimpleNamespace(path="/api/v1/auth/login"),
                              state=SimpleNamespace(user_id="synthetic-user"),
                              headers={"authorization": "Bearer ignored"}, client=SimpleNamespace(host="127.0.0.1"))
    assert client_identity_from_request(request) == "ip:127.0.0.1"


def test_cors_and_request_ids_do_not_trust_arbitrary_headers() -> None:
    from app.core.config import get_settings

    with TestClient(app) as client:
        origin = get_settings().cors_origin_list[0]
        allowed = client.options("/api/v1/auth/login", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        })
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == origin
        assert allowed.headers.get("access-control-allow-credentials") == "true"
        denied = client.options("/api/v1/auth/login", headers={
            "Origin": "https://untrusted.invalid", "Access-Control-Request-Method": "POST",
        })
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers
        response = client.get("/health", headers={"X-Request-ID": "unsafe-log-value"})
        assert response.headers["X-Request-ID"] != "unsafe-log-value"


def test_analytics_discards_nested_and_free_form_personal_data() -> None:
    from app.core.database import SessionLocal, set_rls_context
    from app.models import AnalyticsEvent

    with TestClient(app) as client:
        response = client.post("/api/v1/analytics/events", json={
            "event_name": "search_executed", "consent_granted": True,
            "session_anonymous_id": "person@example.com", "country_code": "person@example.com",
            "properties_json": {"scope": "products", "result_count": 3, "nested": {"email": "person@example.com"}},
        })
        assert response.status_code == 202
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        event = db.get(AnalyticsEvent, uuid.UUID(response.json()["id"]))
        assert event is not None
        assert event.properties_json == {"scope": "products", "result_count": 3}
        assert event.session_anonymous_id == "anon" and event.country_code is None


def test_local_outreach_inbox_does_not_expose_account_messages(monkeypatch, tmp_path) -> None:
    from app.core.config import get_settings
    from app.services.email import LocalInboxEmailAdapter

    settings = get_settings()
    monkeypatch.setattr(settings, "LOCAL_EMAIL_INBOX_PATH", str(tmp_path))
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "local_inbox")
    monkeypatch.setattr(settings, "APP_ENV", "test")
    LocalInboxEmailAdapter(str(tmp_path)).send_transactional(
        to_email="other@example.com", subject="Synthetic recovery", text_body="Synthetic token",
        dedupe_key="recovery-synthetic",
    )
    with TestClient(app) as client:
        user = register(client)
        response = client.get("/api/v1/outreach/local-inbox", headers=bearer(user["access_token"]))
        assert response.status_code == 200
        assert response.json()["messages"] == []


def test_authenticated_webhook_replay_has_no_second_side_effect(monkeypatch) -> None:
    from app.core.config import get_settings

    secret = b"synthetic-webhook-signing-key"
    monkeypatch.setattr(get_settings(), "EMAIL_WEBHOOK_SECRET", "whsec_" + base64.b64encode(secret).decode())
    message_id = "test_" + uuid.uuid4().hex
    timestamp = str(int(time.time()))
    body = b'{"type":"email.bounced","data":{"to":["synthetic@example.com"]}}'
    signature = base64.b64encode(hmac.digest(
        secret, message_id.encode() + b"." + timestamp.encode() + b"." + body, "sha256"
    )).decode()
    headers = {"svix-id": message_id, "svix-timestamp": timestamp, "svix-signature": "v1," + signature}
    with TestClient(app) as client:
        first = client.post("/api/v1/email/webhooks/resend", content=body, headers=headers)
        second = client.post("/api/v1/email/webhooks/resend", content=body, headers=headers)
    assert first.status_code == second.status_code == 202
    assert first.json()["suppressed"] == 1
    assert second.json()["duplicate"] is True
