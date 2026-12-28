"""Verification for preview/staging isolation from production data and admin route auth matrix."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, validate_production_configuration
from app.core.database import AdminSessionLocal, set_rls_context
from app.main import app
from app.models import Membership


def _valid_preview_settings(**overrides) -> Settings:
    base = dict(
        APP_ENV="preview",
        DEBUG=False,
        DEMO_SEED_PASSWORD="",
        JWT_SECRET_KEY="p" * 48,
        VAULT_MASTER_KEY="q" * 48,
        FRONTEND_URL="https://preview.agroverse-isolated.com",
        CORS_ORIGINS="https://preview.agroverse-isolated.com",
        DATABASE_URL="postgresql+psycopg2://prev_app:" + "prev_pw" + "@ep-preview-branch.neon.tech/agroverse",
        DATABASE_ADMIN_URL="postgresql+psycopg2://prev_admin:" + "adm_pw" + "@ep-preview-branch.neon.tech/agroverse",
        REDIS_URL="rediss://default:" + "redis_tok" + "@preview-redis.upstash.io:6379",
        STORAGE_BACKEND="r2",
        S3_BUCKET_NAME="agroverse-private-staging",
        EMAIL_BACKEND="disabled",
        STAGING_OFFLINE_PROVIDERS=True,
        AI_PROVIDER="deterministic",
        AI_ALLOW_DETERMINISTIC_FALLBACK=False,
        ASK_ALLOW_PAID_PROVIDERS=False,
        OUTREACH_DELIVERY_ENABLED=False,
        ASK_OPTIONAL_INTEGRATIONS_ENABLED=False,
        TINYFISH_ENABLED=False,
        TURNSTILE_SITE_KEY="preview_site_key",
        TURNSTILE_SECRET_KEY="prev" + "iew_secret_key",
        TURNSTILE_ENFORCE=True,
        FORBIDDEN_PROD_DB_HOSTS="ep-prod-primary.neon.tech,ep-prod-pooled.neon.tech",
        FORBIDDEN_PROD_STORAGE_BUCKETS="agroverse-prod-docs",
        FORBIDDEN_PROD_REDIS_HOSTS="prod-redis.upstash.io",
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


def _register(client: TestClient, *, prefix: str, org_type: str = "buyer") -> dict:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@preview-iso.example",
            "password": "StrongIsoPassword123!",
            "full_name": f"Iso {prefix}",
            "org_name": f"Iso {prefix} Org {suffix}",
            "org_type": org_type,
            "country_code": "AE",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_clean_isolated_preview_config_passes() -> None:
    validate_production_configuration(_valid_preview_settings())


def test_preview_rejects_missing_localhost_and_default_db_credentials() -> None:
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        validate_production_configuration(
            _valid_preview_settings(DATABASE_URL="postgresql+psycopg2://agroverse:pw@127.0.0.1:5439/agroverse_db")
        )
    with pytest.raises(RuntimeError, match="default local development passwords"):
        validate_production_configuration(
            _valid_preview_settings(
                DATABASE_URL="postgresql+psycopg2://agroverse:" + "agroverse_dev_pass" + "@ep-preview.neon.tech/agroverse"
            )
        )


def test_preview_and_staging_reject_forbidden_prod_resources() -> None:
    for env in ("preview", "staging"):
        # Prod DB host blocked
        with pytest.raises(RuntimeError, match="cannot target a production database host"):
            validate_production_configuration(
                _valid_preview_settings(
                    APP_ENV=env,
                    DATABASE_URL="postgresql+psycopg2://app:RealPass!@ep-prod-primary.neon.tech/agroverse",
                )
            )
        # Prod Redis host blocked
        with pytest.raises(RuntimeError, match="cannot target a production Redis host"):
            validate_production_configuration(
                _valid_preview_settings(
                    APP_ENV=env,
                    REDIS_URL="rediss://default:tok@prod-redis.upstash.io:6379",
                )
            )
        # Prod bucket names blocked
        for bad_bucket in ("agroverse-prod-docs", "agroverse-private", "my-app-prod", "my-app-production"):
            with pytest.raises(RuntimeError, match="cannot target a production bucket"):
                validate_production_configuration(_valid_preview_settings(APP_ENV=env, S3_BUCKET_NAME=bad_bucket))
        # Live Stripe key blocked
        with pytest.raises(RuntimeError, match="live keys are restricted to production"):
            validate_production_configuration(
                _valid_preview_settings(APP_ENV=env, STRIPE_SECRET_KEY="sk" + "_live_should_never_pass_123")
            )


def test_preview_enforces_turnstile_debug_and_fallback_flags() -> None:
    with pytest.raises(RuntimeError, match="DEBUG must be false"):
        validate_production_configuration(_valid_preview_settings(DEBUG=True))
    with pytest.raises(RuntimeError, match="TURNSTILE_ENFORCE must be true"):
        validate_production_configuration(_valid_preview_settings(TURNSTILE_ENFORCE=False))
    with pytest.raises(RuntimeError, match="AI_ALLOW_DETERMINISTIC_FALLBACK must be false"):
        validate_production_configuration(_valid_preview_settings(AI_ALLOW_DETERMINISTIC_FALLBACK=True))


def test_admin_and_debug_routes_auth_matrix(client: TestClient) -> None:
    buyer = _register(client, prefix="nonadmin")
    admin_user = _register(client, prefix="adm")

    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        mem = (
            admin_db.query(Membership)
            .filter_by(user_id=uuid.UUID(admin_user["user"]["id"]), organization_id=uuid.UUID(admin_user["org"]["id"]))
            .one()
        )
        mem.role = "admin"
        admin_db.commit()
    finally:
        admin_db.close()

    protected_routes = (
        "/api/v1/admin/performance",
        "/api/v1/admin/moderation/queue",
        "/api/v1/admin/operations/overview",
        "/api/v1/diagnostics",
    )
    for route in protected_routes:
        # Unauthenticated -> 401
        assert client.get(route).status_code == 401, route
        # Non-admin authenticated buyer -> 403
        assert client.get(route, headers={"Authorization": f"Bearer {buyer['access_token']}"}).status_code == 403, route
        # Authorized admin -> 200
        assert client.get(route, headers={"Authorization": f"Bearer {admin_user['access_token']}"}).status_code == 200, route


def test_cross_tenant_support_request_isolation(client: TestClient) -> None:
    user_a = _register(client, prefix="t-a")
    user_b = _register(client, prefix="t-b")

    created = client.post(
        "/api/v1/support/requests",
        headers={"Authorization": f"Bearer {user_a['access_token']}"},
        json={"topic": "account", "message": "Tenant A private support inquiry details here."},
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]

    # User B cannot read User A's ticket
    assert (
        client.get(
            f"/api/v1/support/requests/{ticket_id}",
            headers={"Authorization": f"Bearer {user_b['access_token']}"},
        ).status_code
        == 404
    )
