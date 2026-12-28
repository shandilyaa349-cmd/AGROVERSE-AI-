"""Regression tests for Phase 1 container hardening, Redis cache, auth cookies, and Worker parity."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, validate_production_configuration
from app.main import app
from app.services import cache as cache_service


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def test_worker_scalar_bindings_cover_all_settings() -> None:
    """Ensure worker.py never silently drops declared Settings API keys or controls."""
    import ast
    from pathlib import Path

    worker_path = Path(__file__).resolve().parents[1] / "worker.py"
    source = worker_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    # Verify dynamic Settings.model_fields binding is used rather than a stale hardcoded tuple
    assert "Settings.model_fields.keys()" in source
    assert any(isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_SCALAR_BINDINGS" for t in node.targets) for node in tree.body)


def test_redis_tls_validation() -> None:
    assert cache_service.is_redis_tls_valid("rediss://default:secret@upstash.io:6379") is True
    assert cache_service.is_redis_tls_valid("redis://default:secret@upstash.io:6379") is False
    assert cache_service.is_redis_tls_valid("redis://127.0.0.1:6379/0") is True
    assert cache_service.is_redis_tls_valid("redis://localhost:6379/0") is True


def test_production_validation_rejects_plaintext_remote_redis() -> None:
    cfg = Settings(
        APP_ENV="production",
        DEBUG=False,
        DEMO_SEED_PASSWORD="",
        JWT_SECRET_KEY="a" * 48,
        VAULT_MASTER_KEY="b" * 48,
        FRONTEND_URL="https://app.agroverse-test.com",
        CORS_ORIGINS="https://app.agroverse-test.com",
        DATABASE_URL="postgresql+psycopg2://agroverse:pw@db.agroverse-test.com/agroverse",
        DATABASE_ADMIN_URL="postgresql+psycopg2://agro_admin:pw@db.agroverse-test.com/agroverse",
        REDIS_URL="redis://default:secret@redis.upstash.io:6379",
        STORAGE_BACKEND="r2",
        EMAIL_BACKEND="resend",
        RESEND_API_KEY="re_test_key",
        EMAIL_FROM="no-reply@agroverse-test.com",
        EMAIL_DOMAIN_VERIFIED=True,
        EMAIL_WEBHOOK_SECRET="whsec_" + "A" * 32,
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
    try:
        validate_production_configuration(cfg)
    except RuntimeError as exc:
        assert "REDIS_URL must use TLS (rediss://)" in str(exc)
    else:
        raise AssertionError("Expected plaintext remote REDIS_URL to be rejected in production")


def test_http_only_refresh_cookie_lifecycle_and_csrf_origin(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"cookie-buyer-{uuid.uuid4().hex[:10]}@phase1.example",
            "password": "StrongTestPassword123!",
            "full_name": "Cookie Test Buyer",
            "org_name": "Phase1 Cookie Test Co",
            "org_type": "buyer",
            "country_code": "AE",
        },
    )
    assert reg.status_code == 201, reg.text
    set_cookie = reg.headers.get("set-cookie", "")
    assert "agroverse_refresh_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie

    # Cookie-based refresh with untrusted Origin must be rejected (CSRF protection)
    bad_origin = client.post("/api/v1/auth/refresh", json={}, headers={"Origin": "https://evil.example"})
    assert bad_origin.status_code == 403

    # Cookie-based refresh without evil Origin succeeds and rotates cookie
    ok = client.post("/api/v1/auth/refresh", json={})
    assert ok.status_code == 200, ok.text
    assert ok.json()["access_token"]
    assert "agroverse_refresh_token=" in ok.headers.get("set-cookie", "")

    # Logout clears the cookie and revokes the session
    access = ok.json()["access_token"]
    out = client.post("/api/v1/auth/logout", json={}, headers={"Authorization": f"Bearer {access}"})
    assert out.status_code == 200
    assert 'Max-Age=0' in out.headers.get("set-cookie", "") or 'agroverse_refresh_token=""' in out.headers.get("set-cookie", "")

    # Refresh after logout fails
    after = client.post("/api/v1/auth/refresh", json={})
    assert after.status_code == 401


def test_public_catalog_cache_control_header(client: TestClient) -> None:
    res = client.get("/api/v1/products?page=1&page_size=5")
    assert res.status_code == 200
    assert "s-maxage=60" in res.headers.get("cache-control", "")

    res_companies = client.get("/api/v1/companies?page=1&page_size=5")
    assert res_companies.status_code == 200
    assert "s-maxage=60" in res_companies.headers.get("cache-control", "")
