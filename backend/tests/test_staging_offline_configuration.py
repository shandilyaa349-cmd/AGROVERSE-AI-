from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.config import Settings, validate_production_configuration
from app.core.worker_bindings import validate_worker_bindings
from app.services.email import get_email_adapter, get_email_status
from app.trade_ai.ai_adapter import AIAdapterManager
from app.trade_ai.schemas import AIProviderType


def staging_settings():
    return Settings(
        APP_ENV="staging", STAGING_OFFLINE_PROVIDERS=True, DEBUG=False,
        FRONTEND_URL="https://staging.agroverse.test", CORS_ORIGINS="https://staging.agroverse.test",
        DATABASE_URL="postgresql+pg8000://runtime@db.test/staging",
        DATABASE_ADMIN_URL="postgresql+pg8000://admin@db.test/staging",
        JWT_SECRET_KEY="j" * 40, VAULT_MASTER_KEY="v" * 40, STORAGE_BACKEND="r2",
        S3_BUCKET_NAME="agroverse-private-staging",
        EMAIL_BACKEND="disabled", AI_PROVIDER="deterministic", AI_ALLOW_DETERMINISTIC_FALLBACK=False,
        TURNSTILE_SITE_KEY="test-site", TURNSTILE_SECRET_KEY="test-secret", TURNSTILE_ENFORCE=True,
        DEMO_SEED_PASSWORD="", ASK_ALLOW_PAID_PROVIDERS=False, OUTREACH_DELIVERY_ENABLED=False,
        ASK_OPTIONAL_INTEGRATIONS_ENABLED=False, TINYFISH_ENABLED=False,
    )


def test_offline_staging_keeps_secure_requirements_and_disables_delivery(monkeypatch):
    settings = staging_settings()
    validate_production_configuration(settings)
    monkeypatch.setattr("app.services.email.get_settings", lambda: settings)
    assert get_email_status(settings)["send_ready"] is False
    assert get_email_adapter().send_transactional(to_email="test@example.com", subject="test", text_body="test").status == "failed"
    settings.TURNSTILE_ENFORCE = False
    with pytest.raises(RuntimeError, match="TURNSTILE_ENFORCE"):
        validate_production_configuration(settings)


@pytest.mark.parametrize("field,value", [
    ("APP_ENV", "production"), ("EMAIL_BACKEND", "resend"), ("AI_PROVIDER", "openai_compatible"),
    ("ASK_ALLOW_PAID_PROVIDERS", True), ("OUTREACH_DELIVERY_ENABLED", True),
    ("ASK_OPTIONAL_INTEGRATIONS_ENABLED", True), ("TINYFISH_ENABLED", True),
])
def test_offline_staging_rejects_external_providers_and_production(field, value):
    settings = staging_settings()
    setattr(settings, field, value)
    with pytest.raises(RuntimeError, match="STAGING_OFFLINE_PROVIDERS|Offline staging"):
        validate_production_configuration(settings)


def test_offline_worker_requires_explicit_controls():
    env = SimpleNamespace(
        APP_ENV="staging", STAGING_OFFLINE_PROVIDERS="true", FRONTEND_URL="https://staging.agroverse.test",
        CORS_ORIGINS="https://staging.agroverse.test", JWT_SECRET_KEY="j" * 40, VAULT_MASTER_KEY="v" * 40,
        TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret", TURNSTILE_ENFORCE="true",
        STORAGE_BACKEND="r2", PRIVATE_STORAGE=object(), EMAIL_BACKEND="disabled",
        AI_PROVIDER="deterministic", AGROVERSE_AI_PROVIDER="deterministic", AGROVERSE_DISABLE_OLLAMA="true",
        ASK_ALLOW_PAID_PROVIDERS="false", OUTREACH_DELIVERY_ENABLED="false",
        ASK_OPTIONAL_INTEGRATIONS_ENABLED="false", TINYFISH_ENABLED="false",
        AI_ALLOW_DETERMINISTIC_FALLBACK="false",
        HYPERDRIVE=SimpleNamespace(connectionString="postgresql://runtime@pool/staging"),
        HYPERDRIVE_ADMIN=SimpleNamespace(connectionString="postgresql://admin@pool/staging"),
    )
    validate_worker_bindings(env)
    env.ASK_ALLOW_PAID_PROVIDERS = "true"
    with pytest.raises(RuntimeError, match="ASK_ALLOW_PAID_PROVIDERS"):
        validate_worker_bindings(env)
    env.ASK_ALLOW_PAID_PROVIDERS = "false"
    env.HYPERDRIVE_ADMIN = env.HYPERDRIVE
    with pytest.raises(RuntimeError, match="separate database role"):
        validate_worker_bindings(env)


def test_deterministic_status_never_probes_external_providers():
    ollama, cloud = Mock(), Mock()
    manager = AIAdapterManager(mode=AIProviderType.DETERMINISTIC, ollama=ollama, openai_compat=cloud)
    status = manager.get_status()
    assert status.active_provider == "deterministic"
    assert status.requires_api_key_for_core_flows is False
    ollama.is_available.assert_not_called()
    cloud.is_available.assert_not_called()


@pytest.mark.parametrize("origin", [
    "https://localhost", "https://127.0.0.1", "https://frontend-staging.example.invalid",
    "https://staging.agroverse.test/path", "https://user@staging.agroverse.test",
    "https://staging.agroverse.test:bad",
])
def test_offline_staging_rejects_unsafe_origins(origin):
    settings = staging_settings()
    settings.FRONTEND_URL = origin
    settings.CORS_ORIGINS = origin
    with pytest.raises(RuntimeError, match="FRONTEND_URL"):
        validate_production_configuration(settings)
