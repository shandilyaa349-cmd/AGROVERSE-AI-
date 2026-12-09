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
        STORAGE_BACKEND="s3",
        S3_BUCKET_NAME="agroverse-private",
        S3_ACCESS_KEY_ID="access",
        S3_SECRET_ACCESS_KEY="secret",
        EMAIL_BACKEND="resend",
        RESEND_API_KEY="re_test",
        EMAIL_FROM="notifications@agroverse.com",
        EMAIL_DOMAIN_VERIFIED=True,
        EMAIL_WEBHOOK_SECRET="webhook-secret",
        EMAIL_UNSUBSCRIBE_URL="https://app.agroverse.example/unsubscribe",
        TURNSTILE_SITE_KEY="0x4AAAAAAA",
        TURNSTILE_SECRET_KEY="0x4BBBBBBB",
        TURNSTILE_ENFORCE=True,
        DEMO_SEED_PASSWORD="",
    )


def test_valid_production_configuration_passes() -> None:
    validate_production_configuration(_valid_production_settings())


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
