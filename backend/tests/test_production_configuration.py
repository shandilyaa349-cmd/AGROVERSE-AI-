import base64
import sys

from app.core.config import Settings, validate_production_configuration


def _valid_production_settings() -> Settings:
    return Settings(
        APP_ENV="production",
        DEBUG=False,
        FRONTEND_URL="https://app.agroverse.example",
        CORS_ORIGINS="https://app.agroverse.example",
        DATABASE_URL="postgresql+psycopg2://app:secret@db.internal/agroverse",
        DATABASE_ADMIN_URL="postgresql+psycopg2://admin:secret@db.internal/agroverse",
        JWT_SECRET_KEY="production-" + "secret-value-that-is-longer-than-32-bytes",
        VAULT_MASTER_KEY="vault-production-secret-that-is-longer-than-32-bytes",
        STORAGE_BACKEND="s3",
        S3_BUCKET_NAME="agroverse-private",
        S3_ACCESS_KEY_ID="access",
        S3_SECRET_ACCESS_KEY="secret",
        EMAIL_BACKEND="resend",
        RESEND_API_KEY="re_test",
        EMAIL_FROM="notifications@agroverse.com",
        EMAIL_DOMAIN_VERIFIED=True,
        EMAIL_WEBHOOK_SECRET="whsec_" + base64.b64encode(b"test-signing-key").decode(),
        EMAIL_UNSUBSCRIBE_URL="https://app.agroverse.example/unsubscribe",
        TURNSTILE_SITE_KEY="0x4AAAAAAA",
        TURNSTILE_SECRET_KEY="0x4BBBBBBB",
        TURNSTILE_ENFORCE=True,
        AI_PROVIDER="openai_compatible",
        AI_ALLOW_DETERMINISTIC_FALLBACK=False,
        OPENAI_COMPAT_BASE_URL="https://api.agroverse.example/v1",
        OPENAI_COMPAT_API_KEY="provider-secret",
        OPENAI_COMPAT_MODEL="agroverse-model",
        DEMO_SEED_PASSWORD="",
    )


def test_valid_production_configuration_passes() -> None:
    validate_production_configuration(_valid_production_settings())


def test_production_r2_configuration_does_not_require_s3_credentials_or_boto3(monkeypatch) -> None:
    settings = _valid_production_settings()
    settings.STORAGE_BACKEND = "r2"
    settings.S3_BUCKET_NAME = ""
    settings.S3_ACCESS_KEY_ID = ""
    settings.S3_SECRET_ACCESS_KEY = ""
    monkeypatch.setitem(sys.modules, "boto3", None)

    validate_production_configuration(settings)


def test_production_s3_requires_boto3(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "boto3", None)

    try:
        validate_production_configuration(_valid_production_settings())
    except RuntimeError as exc:
        assert "boto3 is required" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected production S3 validation to require boto3")


def test_production_requires_a_distinct_vault_key() -> None:
    missing = _valid_production_settings()
    missing.VAULT_MASTER_KEY = ""
    try:
        validate_production_configuration(missing)
    except RuntimeError as exc:
        assert "VAULT_MASTER_KEY must be configured" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected production configuration to require VAULT_MASTER_KEY")

    reused = _valid_production_settings()
    reused.VAULT_MASTER_KEY = reused.JWT_SECRET_KEY
    try:
        validate_production_configuration(reused)
    except RuntimeError as exc:
        assert "different from JWT_SECRET_KEY" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected production configuration to separate Vault and JWT keys")


def test_production_requires_a_valid_resend_webhook_signing_secret() -> None:
    settings = _valid_production_settings()
    settings.EMAIL_WEBHOOK_SECRET = "generic-shared-token"

    try:
        validate_production_configuration(settings)
    except RuntimeError as exc:
        assert "EMAIL_WEBHOOK_SECRET must be a valid Resend signing secret" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected production configuration to reject a generic webhook token")


def test_local_defaults_are_rejected_for_production() -> None:
    settings = Settings(APP_ENV="production")

    try:
        validate_production_configuration(settings)
    except RuntimeError as exc:
        message = str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected unsafe production defaults to be rejected")

    assert "FRONTEND_URL" in message
    assert "STORAGE_BACKEND" in message
    assert "TURNSTILE_ENFORCE" in message
