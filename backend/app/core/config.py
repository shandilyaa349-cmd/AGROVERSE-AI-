from functools import lru_cache
from typing import List
from urllib.parse import urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.resend_webhook import is_resend_signing_secret_valid


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AGROVERSE AI"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    # Local verification defaults. Docker overrides these through compose env vars.
    BACKEND_PORT: int = 8001
    FRONTEND_URL: str = "http://localhost:3001"
    CORS_ORIGINS: str = (
        "http://localhost:3001,http://127.0.0.1:3001,https://frontend.shandilyaa349.workers.dev"
    )

    DATABASE_URL: str = "postgresql+pg8000://agroverse:agroverse_dev_pass@127.0.0.1:5439/agroverse_db"
    DATABASE_ADMIN_URL: str = (
        "postgresql+pg8000://agro_admin:agroverse_admin_pass@127.0.0.1:5439/agroverse_db"
    )

    JWT_SECRET_KEY: str = "change-me-local-dev-only-jwt-secret-key-minimum-32-bytes"
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "agroverse-auth"
    JWT_AUDIENCE: str = "agroverse-api"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DOWNLOAD_TOKEN_EXPIRE_SECONDS: int = 120

    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "./storage_data"
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET_NAME: str = "agroverse-private"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"
    S3_PRESIGNED_URL_TTL_SECONDS: int = 120
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB

    EMAIL_BACKEND: str = "local_inbox"
    LOCAL_EMAIL_INBOX_PATH: str = "./storage_data/email_inbox"
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "no-reply@agroverse.example"
    EMAIL_REPLY_TO: str = ""
    EMAIL_DOMAIN_VERIFIED: bool = False
    EMAIL_WEBHOOK_SECRET: str = ""
    EMAIL_UNSUBSCRIBE_URL: str = ""

    TURNSTILE_SITE_KEY: str = ""
    TURNSTILE_SECRET_KEY: str = ""
    TURNSTILE_ENFORCE: bool = False
    DEMO_SEED_PASSWORD: str = ""

    AI_PROVIDER: str = "fallback"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    ASK_EMBEDDING_PROVIDER: str = "disabled"
    ASK_EMBEDDING_MODEL: str = "nomic-embed-text"
    ASK_EMBEDDING_BASE_URL: str = "http://127.0.0.1:11434"
    ASK_EMBEDDING_API_KEY: str = ""
    SEARXNG_BASE_URL: str = ""
    OPENAI_COMPAT_BASE_URL: str = ""
    OPENAI_COMPAT_API_KEY: str = ""
    OPENAI_COMPAT_MODEL: str = ""
    # Development/test may use the deterministic taxonomy helper. Secure
    # environments must opt in explicitly; provider outages must be visible.
    AI_ALLOW_DETERMINISTIC_FALLBACK: bool = True

    # Section 7 Optional Integrations, Plugins & MCP (disabled by default)
    ASK_OPTIONAL_INTEGRATIONS_ENABLED: bool = False
    ASK_MCP_CLIENT_ENABLED: bool = False
    ASK_MCP_SERVER_ENABLED: bool = False
    VAULT_MASTER_KEY: str = ""
    ASK_BROWSER_MAX_TIMEOUT_MINUTES: int = 60
    ASK_FETCH_MAX_URLS: int = 10
    MONITOR_SCHEDULER_ENABLED: bool = True
    MONITOR_SCHEDULER_INTERVAL_SECONDS: int = 60
    SCHEDULER_MAX_JOBS_PER_TICK: int = 5
    SCHEDULER_MAX_MONITOR_RULES_PER_TICK: int = 5
    # Optional TinyFish web layer.  It is never used unless both the feature
    # flag and TINYFISH_ENABLED are true and a server-side key is present.
    TINYFISH_ENABLED: bool = False
    TINYFISH_MODE: str = "off"  # off | fallback | primary
    TINYFISH_API_KEY: str = ""
    TINYFISH_TIMEOUT_SECONDS: float = 30.0
    TINYFISH_SEARCH_URL: str = "https://api.search.tinyfish.ai"
    TINYFISH_FETCH_URL: str = "https://api.fetch.tinyfish.ai"
    TINYFISH_BROWSER_URL: str = "https://api.browser.tinyfish.ai"
    TINYFISH_RESEARCH_URL: str = "https://agent.tinyfish.ai"

    # Official aggregate-data connectors.  Preview access is opt-in so local
    # startup never makes an external request unexpectedly.
    UN_COMTRADE_API_KEY: str = ""
    UN_COMTRADE_SUBSCRIPTION_KEY: str = ""
    UN_COMTRADE_PUBLIC_PREVIEW_ENABLED: bool = False
    UN_COMTRADE_API_URL: str = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
    UN_COMTRADE_PREVIEW_URL: str = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
    FAOSTAT_LIVE_ENABLED: bool = False
    FAOSTAT_API_BASE_URL: str = "https://faostatservices.fao.org/api/v1/en"
    FAOSTAT_TRADE_DOMAIN: str = "TM"
    APEDA_API_BASE_URL: str = ""
    APEDA_API_KEY: str = ""
    APEDA_API_PATH: str = ""
    DGFT_API_BASE_URL: str = ""
    DGFT_API_KEY: str = ""
    DGFT_API_PATH: str = ""
    # Registry verification endpoints are separate from aggregate trade-flow
    # adapters. These are partner/onboarding credentials and stay empty by
    # default so local startup remains deterministic and manual-review based.
    APEDA_REGISTRY_API_BASE_URL: str = ""
    APEDA_REGISTRY_API_KEY: str = ""
    APEDA_REGISTRY_API_PATH: str = ""
    DGFT_REGISTRY_API_BASE_URL: str = ""
    DGFT_REGISTRY_API_KEY: str = ""
    DGFT_REGISTRY_API_PATH: str = ""
    # Optional generic authority/partner adapter for registry types that do
    # not have a dedicated country-specific integration yet.
    REGISTRY_API_BASE_URL: str = ""
    REGISTRY_API_KEY: str = ""
    REGISTRY_API_PATH: str = ""

    DEFAULT_ORG_AI_DAILY_BUDGET: int = 50
    DEFAULT_ORG_UPLOAD_BYTES_CAP: int = 100 * 1024 * 1024  # 100 MB

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


def validate_production_configuration(settings: Settings) -> None:
    """Refuse startup when a secure deployment still contains local-only defaults.

    ``staging`` intentionally uses the same fail-closed checks as production so
    a staging deployment can exercise the real security boundary before release.
    Local development and tests keep their explicit offline defaults.
    """
    environment = settings.APP_ENV.strip().lower()
    if environment not in {"staging", "production"}:
        return

    errors: list[str] = []
    if settings.DEMO_SEED_PASSWORD.strip():
        errors.append("DEMO_SEED_PASSWORD must be empty in secure environments")
    if settings.DEBUG:
        errors.append("DEBUG must be false in secure environments")
    if len(settings.JWT_SECRET_KEY) < 32 or settings.JWT_SECRET_KEY.startswith("change-me-local-dev-only"):
        errors.append("JWT_SECRET_KEY must be a strong secure-environment secret")
    vault_key = settings.VAULT_MASTER_KEY.strip()
    if not vault_key:
        errors.append("VAULT_MASTER_KEY must be configured as a dedicated secure-environment secret")
    elif vault_key == settings.JWT_SECRET_KEY:
        errors.append("VAULT_MASTER_KEY must be different from JWT_SECRET_KEY")

    frontend = urlparse(settings.FRONTEND_URL)
    if frontend.scheme != "https" or not frontend.netloc:
        errors.append("FRONTEND_URL must be an HTTPS public origin in secure environments")
    origins = settings.cors_origin_list
    if not origins or "*" in origins:
        errors.append("CORS_ORIGINS must list explicit HTTPS frontend origins")
    elif any(urlparse(origin).scheme != "https" or not urlparse(origin).netloc for origin in origins):
        errors.append("CORS_ORIGINS may not contain localhost, HTTP, or malformed origins in production")

    for name, database_url in (
        ("DATABASE_URL", settings.DATABASE_URL),
        ("DATABASE_ADMIN_URL", settings.DATABASE_ADMIN_URL),
    ):
        hostname = (urlparse(database_url).hostname or "").lower()
        if hostname in {"", "localhost", "127.0.0.1", "::1"}:
            errors.append(f"{name} must point to managed/private secure-environment PostgreSQL")

    storage_backend = settings.STORAGE_BACKEND.strip().lower()
    if storage_backend not in {"s3", "r2", "minio"}:
        errors.append("STORAGE_BACKEND must be s3, r2, or minio in secure environments")
    if storage_backend in {"s3", "minio"}:
        if (
            not settings.S3_BUCKET_NAME.strip()
            or not settings.S3_ACCESS_KEY_ID.strip()
            or not settings.S3_SECRET_ACCESS_KEY.strip()
        ):
            errors.append("S3_BUCKET_NAME, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY are required")
        try:
            import boto3  # noqa: F401
        except ImportError:
            errors.append("boto3 is required when S3-compatible storage is enabled")

    if settings.EMAIL_BACKEND.strip().lower() == "local_inbox":
        errors.append("EMAIL_BACKEND=local_inbox is development-only")
    email_from = settings.EMAIL_FROM.strip().lower()
    email_domain = email_from.rsplit("@", 1)[-1] if "@" in email_from else ""
    if not settings.RESEND_API_KEY.strip() or not settings.EMAIL_DOMAIN_VERIFIED:
        errors.append("Transactional email provider and verified sender domain are required")
    if not email_domain or email_domain.endswith(".example") or "." not in email_domain:
        errors.append("EMAIL_FROM must use a real production sending domain")
    if not is_resend_signing_secret_valid(settings.EMAIL_WEBHOOK_SECRET.strip()):
        errors.append("EMAIL_WEBHOOK_SECRET must be a valid Resend signing secret (whsec_...)")
    if not settings.EMAIL_UNSUBSCRIBE_URL.strip():
        errors.append("Email unsubscribe configuration is required")

    if not settings.TURNSTILE_SITE_KEY.strip() or not settings.TURNSTILE_SECRET_KEY.strip():
        errors.append("TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY are required")
    if not settings.TURNSTILE_ENFORCE:
        errors.append("TURNSTILE_ENFORCE must be true")

    if settings.AI_ALLOW_DETERMINISTIC_FALLBACK:
        errors.append("AI_ALLOW_DETERMINISTIC_FALLBACK must be false in secure environments")
    provider = settings.AI_PROVIDER.strip().lower()
    if provider in {"fallback", "deterministic"}:
        errors.append("AI_PROVIDER must select a live provider in secure environments")
    if provider in {"auto", "openai_compatible"} and (
        not settings.OPENAI_COMPAT_BASE_URL.strip()
        or not settings.OPENAI_COMPAT_API_KEY.strip()
        or not settings.OPENAI_COMPAT_MODEL.strip()
    ):
        errors.append(
            "OPENAI_COMPAT_BASE_URL, OPENAI_COMPAT_API_KEY, and OPENAI_COMPAT_MODEL are required for the configured AI provider"
        )
    if provider == "ollama" and not settings.OLLAMA_BASE_URL.strip():
        errors.append("OLLAMA_BASE_URL is required when AI_PROVIDER=ollama")

    if errors:
        raise RuntimeError("Production configuration is incomplete: " + "; ".join(errors))


@lru_cache
def get_settings() -> Settings:
    return Settings()
