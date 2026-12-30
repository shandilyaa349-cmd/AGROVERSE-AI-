from functools import lru_cache
from ipaddress import ip_address
from typing import List
from urllib.parse import urlparse

from pydantic import Field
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
    DEVELOPER_LIVE_KEYS_ENABLED: bool = False
    DEVELOPER_KEY_REQUESTS_PER_MINUTE: int = Field(default=60, ge=1, le=10000)
    DEVELOPER_ORG_REQUESTS_PER_MINUTE: int = Field(default=300, ge=1, le=100000)
    DEVELOPER_RESEARCH_REQUESTS_PER_MINUTE: int = Field(default=10, ge=1, le=1000)
    BILLING_SIMULATION_ENABLED: bool = True
    # Local preview only. Zero keeps normal plan limits, including in development.
    LOCAL_RESEARCH_TEST_ALLOWANCE: int = Field(default=0, ge=0, le=10000)
    BILLING_SIMULATION_WEBHOOK_SECRET: str = Field(default="", repr=False)
    BILLING_MONTHLY_DIRECT_COST_USD: float | None = Field(default=None, ge=0)
    # Server-only Stripe SaaS subscription billing (never used for marketplace trade escrow).
    STRIPE_BILLING_ENABLED: bool = False
    STRIPE_SECRET_KEY: str = Field(default="", repr=False)
    STRIPE_WEBHOOK_SECRET: str = Field(default="", repr=False)
    STRIPE_PRICE_PRO_BUYER_MONTHLY: str = ""
    STRIPE_PRICE_PRO_BUYER_ANNUAL: str = ""
    STRIPE_PRICE_PRO_SUPPLIER_MONTHLY: str = ""
    STRIPE_PRICE_PRO_SUPPLIER_ANNUAL: str = ""
    # Explicit opt-in for isolated staging without paid AI or outbound email.
    STAGING_OFFLINE_PROVIDERS: bool = False
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    # Local verification defaults. Docker overrides these through compose env vars.
    BACKEND_PORT: int = 8001
    FRONTEND_URL: str = "http://localhost:3001"
    CORS_ORIGINS: str = (
        "http://localhost:3001,http://127.0.0.1:3001,https://frontend.shandilyaa349.workers.dev"
    )

    DATABASE_URL: str = Field(
        default="postgresql+pg8000://agroverse:agroverse_dev_pass@127.0.0.1:5439/agroverse_db",
        repr=False,
    )
    DATABASE_ADMIN_URL: str = Field(
        default="postgresql+pg8000://agro_admin:agroverse_admin_pass@127.0.0.1:5439/agroverse_db",
        repr=False,
    )
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_ADMIN_POOL_SIZE: int = Field(default=2, ge=1, le=20)
    DB_ADMIN_MAX_OVERFLOW: int = Field(default=2, ge=0, le=20)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=120)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60, le=86400)

    # Shared Redis / Upstash cache & rate limiting (optional locally, TLS required in prod)
    REDIS_URL: str = Field(default="", repr=False)
    CACHE_ENABLED: bool = True
    PUBLIC_CATALOG_CACHE_TTL_SECONDS: int = Field(default=60, ge=0, le=3600)

    # Preview/staging anti-production-leak blocklists (comma-separated, case-insensitive)
    FORBIDDEN_PROD_DB_HOSTS: str = ""
    FORBIDDEN_PROD_STORAGE_BUCKETS: str = ""
    FORBIDDEN_PROD_REDIS_HOSTS: str = ""

    # Optional observability (Sentry is no-op when DSN is empty)
    SENTRY_DSN: str = Field(default="", repr=False)
    SENTRY_TRACES_SAMPLE_RATE: float = Field(default=0.1, ge=0.0, le=1.0)
    SLOW_QUERY_THRESHOLD_MS: float = Field(default=250.0, ge=0.0, le=60000.0)

    JWT_SECRET_KEY: str = Field(
        default="change-me-local-dev-only-jwt-secret-key-minimum-32-bytes",
        repr=False,
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "agroverse-auth"
    JWT_AUDIENCE: str = "agroverse-api"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DOWNLOAD_TOKEN_EXPIRE_SECONDS: int = 120
    AUTH_COOKIE_SAMESITE: str = "lax"
    AUTH_COOKIE_DOMAIN: str = ""
    AUTH_RETURN_REFRESH_TOKEN_IN_BODY: bool = True

    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "./storage_data"
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET_NAME: str = "agroverse-private"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = Field(default="", repr=False)
    S3_REGION: str = "auto"
    S3_PRESIGNED_URL_TTL_SECONDS: int = 120
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB

    EMAIL_BACKEND: str = "local_inbox"
    OUTREACH_DELIVERY_ENABLED: bool = False
    LOCAL_EMAIL_INBOX_PATH: str = "./storage_data/email_inbox"
    RESEND_API_KEY: str = Field(default="", repr=False)
    EMAIL_FROM: str = "no-reply@agroverse.example"
    EMAIL_REPLY_TO: str = ""
    EMAIL_DOMAIN_VERIFIED: bool = False
    EMAIL_WEBHOOK_SECRET: str = Field(default="", repr=False)
    EMAIL_UNSUBSCRIBE_URL: str = ""

    TURNSTILE_SITE_KEY: str = ""
    TURNSTILE_SECRET_KEY: str = Field(default="", repr=False)
    TURNSTILE_ENFORCE: bool = False
    DEMO_SEED_PASSWORD: str = Field(default="", repr=False)

    AI_PROVIDER: str = "fallback"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    GEMINI_API_KEY: str = Field(default="", repr=False)
    GROQ_API_KEY: str = Field(default="", repr=False)
    NVIDIA_API_KEY: str = Field(default="", repr=False)
    OPENROUTER_API_KEY: str = Field(default="", repr=False)
    OPENAI_API_KEY: str = Field(default="", repr=False)
    AI_PROVIDER_ENV_ORGANIZATIONS: str = ""
    ASK_EMBEDDING_PROVIDER: str = "disabled"
    ASK_EMBEDDING_MODEL: str = "nomic-embed-text"
    ASK_EMBEDDING_BASE_URL: str = "http://127.0.0.1:11434"
    ASK_EMBEDDING_API_KEY: str = Field(default="", repr=False)
    ASK_ALLOW_PAID_PROVIDERS: bool = False
    # Disable public web search and retrieval for isolated/offline environments.
    ASK_PUBLIC_WEB_ENABLED: bool = True
    # Exact registry domains licensed for automated search-index discovery.
    # Empty by default. This does not authorize fetching directory pages.
    ASK_DIRECTORY_SEARCH_ALLOWED_DOMAINS: str = ""
    ASK_MAX_ESTIMATED_COST_USD: float = Field(default=0.50, ge=0, le=1000)
    # Operator-supplied upper bound covering both input and output token pricing.
    ASK_CLOUD_MAX_USD_PER_1K_TOKENS: float = Field(default=0, ge=0, le=1000)
    ASK_CLOUD_MAX_TOKENS_PER_IMAGE: int = Field(default=0, ge=0, le=1000000)
    ASK_EMBEDDING_TIMEOUT_SECONDS: float = Field(default=20, ge=1, le=120)
    SEARXNG_BASE_URL: str = ""
    OPENAI_COMPAT_BASE_URL: str = ""
    OPENAI_COMPAT_API_KEY: str = Field(default="", repr=False)
    OPENAI_COMPAT_MODEL: str = ""
    ANTHROPIC_API_KEY: str = Field(default="", repr=False)
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com"
    ANTHROPIC_MODEL: str = "claude-opus-4-6"
    NVIDIA_NIM_API_KEY: str = Field(default="", repr=False)
    NVIDIA_NIM_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    NVIDIA_NIM_MODEL: str = "meta/llama-3.3-70b-instruct"
    # Development/test may use the deterministic taxonomy helper. Secure
    # environments must opt in explicitly; provider outages must be visible.
    AI_ALLOW_DETERMINISTIC_FALLBACK: bool = True

    # Section 7 Optional Integrations, Plugins & MCP (disabled by default)
    ASK_OPTIONAL_INTEGRATIONS_ENABLED: bool = False
    ASK_MCP_CLIENT_ENABLED: bool = False
    ASK_MCP_SERVER_ENABLED: bool = False
    VAULT_MASTER_KEY: str = Field(default="", repr=False)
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
    TINYFISH_MAX_PARALLEL_SEARCHES: int = Field(default=1, ge=1, le=3)
    TINYFISH_API_KEY: str = Field(default="", repr=False)
    TINYFISH_TIMEOUT_SECONDS: float = 30.0
    TINYFISH_SEARCH_URL: str = "https://api.search.tinyfish.ai"
    TINYFISH_FETCH_URL: str = "https://api.fetch.tinyfish.ai"
    TINYFISH_BROWSER_URL: str = "https://api.browser.tinyfish.ai"
    TINYFISH_RESEARCH_URL: str = "https://agent.tinyfish.ai"

    # Official aggregate-data connectors.  Preview access is opt-in so local
    # startup never makes an external request unexpectedly.
    UN_COMTRADE_API_KEY: str = Field(default="", repr=False)
    UN_COMTRADE_SUBSCRIPTION_KEY: str = Field(default="", repr=False)
    UN_COMTRADE_PUBLIC_PREVIEW_ENABLED: bool = True
    UN_COMTRADE_API_URL: str = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
    UN_COMTRADE_PREVIEW_URL: str = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
    FAOSTAT_LIVE_ENABLED: bool = False
    FAOSTAT_API_BASE_URL: str = "https://faostatservices.fao.org/api/v1/en"
    FAOSTAT_TRADE_DOMAIN: str = "TM"
    APEDA_API_BASE_URL: str = ""
    APEDA_API_KEY: str = Field(default="", repr=False)
    APEDA_API_PATH: str = ""
    DGFT_API_BASE_URL: str = ""
    DGFT_API_KEY: str = Field(default="", repr=False)
    DGFT_API_PATH: str = ""
    # Registry verification endpoints are separate from aggregate trade-flow
    # adapters. These are partner/onboarding credentials and stay empty by
    # default so local startup remains deterministic and manual-review based.
    APEDA_REGISTRY_API_BASE_URL: str = ""
    APEDA_REGISTRY_API_KEY: str = Field(default="", repr=False)
    APEDA_REGISTRY_API_PATH: str = ""
    DGFT_REGISTRY_API_BASE_URL: str = ""
    DGFT_REGISTRY_API_KEY: str = Field(default="", repr=False)
    DGFT_REGISTRY_API_PATH: str = ""
    GSTIN_REGISTRY_API_BASE_URL: str = ""
    GSTIN_REGISTRY_API_KEY: str = Field(default="", repr=False)
    GSTIN_REGISTRY_API_PATH: str = ""
    # Optional generic authority/partner adapter for registry types that do
    # not have a dedicated country-specific integration yet.
    REGISTRY_API_BASE_URL: str = ""
    REGISTRY_API_KEY: str = Field(default="", repr=False)

    # Autonomous Company Intelligence Engine (keyless public registries + optional keys)
    COMPANY_INTEL_LIVE_ENABLED: bool = True
    COMPANY_INTEL_CACHE_TTL_SECONDS: int = Field(default=900, ge=0, le=86400)
    COMPANY_INTEL_REQUEST_TIMEOUT_SECONDS: float = Field(default=8.0, ge=1.0, le=60.0)
    SEC_EDGAR_USER_AGENT: str = "AGROVERSE-AI/2.5 (contact@agroverse.example)"
    COMPANIES_HOUSE_API_KEY: str = Field(default="", repr=False)
    OPENCORPORATES_API_KEY: str = Field(default="", repr=False)
    DATA_GOV_IN_API_KEY: str = Field(default="", repr=False)
    MCA_API_RESOURCE_ID: str = ""
    REGISTRY_API_PATH: str = ""

    DEFAULT_ORG_AI_DAILY_BUDGET: int = 50
    DEFAULT_ORG_UPLOAD_BYTES_CAP: int = 100 * 1024 * 1024  # 100 MB

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


def _secure_origin(value: str) -> bool:
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
        _ = parsed.port  # Reject malformed ports.
        if (parsed.scheme != "https" or not host or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment
                or host == "localhost" or host.endswith((".localhost", ".invalid"))):
            return False
        try:
            return ip_address(host).is_global
        except ValueError:
            return "." in host
    except ValueError:
        return False


def validate_production_configuration(settings: Settings) -> None:
    """Refuse startup when a secure deployment still contains local-only or production-leaked defaults.

    ``preview`` and ``staging`` intentionally use the same fail-closed checks as production
    plus explicit blocklists preventing accidental connections to production databases,
    storage buckets, Redis hosts, or live Stripe credentials.
    """
    environment = settings.APP_ENV.strip().lower()
    if environment not in {"preview", "staging", "production"}:
        return

    errors: list[str] = []
    non_prod_secure = environment in {"preview", "staging"}
    offline_staging = non_prod_secure and settings.STAGING_OFFLINE_PROVIDERS
    if settings.STAGING_OFFLINE_PROVIDERS and not non_prod_secure:
        errors.append("STAGING_OFFLINE_PROVIDERS is restricted to preview/staging")
    if offline_staging and (
        settings.EMAIL_BACKEND.strip().lower() != "disabled"
        or settings.AI_PROVIDER.strip().lower() != "deterministic"
        or settings.ASK_ALLOW_PAID_PROVIDERS
        or settings.OUTREACH_DELIVERY_ENABLED
        or settings.ASK_OPTIONAL_INTEGRATIONS_ENABLED
        or settings.TINYFISH_ENABLED
    ):
        errors.append("Offline staging requires disabled email, deterministic AI, and disabled paid integrations and outreach")
    if settings.DEMO_SEED_PASSWORD.strip():
        errors.append("DEMO_SEED_PASSWORD must be empty in secure environments")
    if settings.DEBUG:
        errors.append("DEBUG must be false in secure environments")
    if len(settings.JWT_SECRET_KEY) < 32 or settings.JWT_SECRET_KEY.startswith("change-me-local-dev-only"):
        errors.append("JWT_SECRET_KEY must be a strong secure-environment secret")
    vault_key = settings.VAULT_MASTER_KEY.strip()
    if not vault_key:
        errors.append("VAULT_MASTER_KEY must be configured as a dedicated secure-environment secret")
    elif non_prod_secure and len(vault_key) < 32:
        errors.append("VAULT_MASTER_KEY must contain at least 32 characters")
    elif vault_key == settings.JWT_SECRET_KEY:
        errors.append("VAULT_MASTER_KEY must be different from JWT_SECRET_KEY")

    frontend = urlparse(settings.FRONTEND_URL)
    if (frontend.scheme != "https" or not frontend.netloc
            or (non_prod_secure and not _secure_origin(settings.FRONTEND_URL))):
        errors.append("FRONTEND_URL must be an HTTPS public origin in secure environments")
    origins = settings.cors_origin_list
    if not origins or "*" in origins:
        errors.append("CORS_ORIGINS must list explicit HTTPS frontend origins")
    elif any(urlparse(origin).scheme != "https" or not urlparse(origin).netloc
             or (non_prod_secure and not _secure_origin(origin)) for origin in origins):
        errors.append("CORS_ORIGINS may not contain localhost, HTTP, or malformed origins in production")
    elif non_prod_secure and settings.FRONTEND_URL not in origins:
        errors.append("CORS_ORIGINS must include FRONTEND_URL")

    forbidden_db_hosts = {
        h.strip().lower() for h in settings.FORBIDDEN_PROD_DB_HOSTS.split(",") if h.strip()
    }
    for name, database_url in (
        ("DATABASE_URL", settings.DATABASE_URL),
        ("DATABASE_ADMIN_URL", settings.DATABASE_ADMIN_URL),
    ):
        parsed_db = urlparse(database_url)
        hostname = (parsed_db.hostname or "").lower()
        if hostname in {"", "localhost", "127.0.0.1", "::1"}:
            errors.append(f"{name} must point to managed/private secure-environment PostgreSQL")
        if non_prod_secure and (parsed_db.password or "") in {"agroverse_dev_pass", "agroverse_admin_pass"}:
            errors.append(f"{name} must not use default local development passwords in {environment}")
        if non_prod_secure and hostname and hostname in forbidden_db_hosts:
            errors.append(f"{name} cannot target a production database host in {environment}")

    redis_url = settings.REDIS_URL.strip()
    forbidden_redis_hosts = {
        h.strip().lower() for h in settings.FORBIDDEN_PROD_REDIS_HOSTS.split(",") if h.strip()
    }
    if redis_url:
        parsed_redis = urlparse(redis_url)
        redis_host = (parsed_redis.hostname or "").lower()
        if redis_host not in {"localhost", "127.0.0.1", "::1"} and parsed_redis.scheme != "rediss":
            errors.append("REDIS_URL must use TLS (rediss://) in secure environments")
        if non_prod_secure and redis_host and redis_host in forbidden_redis_hosts:
            errors.append(f"REDIS_URL cannot target a production Redis host in {environment}")

    cookie_samesite = settings.AUTH_COOKIE_SAMESITE.strip().lower()
    if cookie_samesite not in {"lax", "strict", "none"}:
        errors.append("AUTH_COOKIE_SAMESITE must be lax, strict, or none")

    if settings.STRIPE_SECRET_KEY.strip().startswith("sk_live_") and environment != "production":
        errors.append("STRIPE_SECRET_KEY live keys are restricted to production")
    if settings.STRIPE_BILLING_ENABLED:
        if not settings.STRIPE_SECRET_KEY.strip():
            errors.append("STRIPE_SECRET_KEY is required when STRIPE_BILLING_ENABLED=true")
        if not settings.STRIPE_WEBHOOK_SECRET.strip().startswith("whsec_"):
            errors.append("STRIPE_WEBHOOK_SECRET (whsec_...) is required when STRIPE_BILLING_ENABLED=true")
        if not any((
            settings.STRIPE_PRICE_PRO_BUYER_MONTHLY.strip(),
            settings.STRIPE_PRICE_PRO_BUYER_ANNUAL.strip(),
            settings.STRIPE_PRICE_PRO_SUPPLIER_MONTHLY.strip(),
            settings.STRIPE_PRICE_PRO_SUPPLIER_ANNUAL.strip(),
        )):
            errors.append("At least one STRIPE_PRICE_* allowlist ID is required when STRIPE_BILLING_ENABLED=true")

    storage_backend = settings.STORAGE_BACKEND.strip().lower()
    if storage_backend not in {"s3", "r2", "minio"}:
        errors.append("STORAGE_BACKEND must be s3, r2, or minio in secure environments")
    if not (1 <= int(settings.S3_PRESIGNED_URL_TTL_SECONDS) <= 300):
        errors.append("S3_PRESIGNED_URL_TTL_SECONDS must be between 1 and 300")
    if not (1 <= int(settings.DOWNLOAD_TOKEN_EXPIRE_SECONDS) <= 300):
        errors.append("DOWNLOAD_TOKEN_EXPIRE_SECONDS must be between 1 and 300")
    if non_prod_secure:
        bucket = settings.S3_BUCKET_NAME.strip().lower()
        forbidden_buckets = {
            b.strip().lower() for b in settings.FORBIDDEN_PROD_STORAGE_BUCKETS.split(",") if b.strip()
        }
        if bucket in forbidden_buckets or bucket == "agroverse-private" or bucket.endswith(("-prod", "-production")):
            errors.append(f"S3_BUCKET_NAME '{settings.S3_BUCKET_NAME}' cannot target a production bucket in {environment}")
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

    if not offline_staging and settings.EMAIL_BACKEND.strip().lower() == "local_inbox":
        errors.append("EMAIL_BACKEND=local_inbox is development-only")
    email_from = settings.EMAIL_FROM.strip().lower()
    email_domain = email_from.rsplit("@", 1)[-1] if "@" in email_from else ""
    if not offline_staging and (not settings.RESEND_API_KEY.strip() or not settings.EMAIL_DOMAIN_VERIFIED):
        errors.append("Transactional email provider and verified sender domain are required")
    if not offline_staging and (not email_domain or email_domain.endswith(".example") or "." not in email_domain):
        errors.append("EMAIL_FROM must use a real production sending domain")
    if not offline_staging and not is_resend_signing_secret_valid(settings.EMAIL_WEBHOOK_SECRET.strip()):
        errors.append("EMAIL_WEBHOOK_SECRET must be a valid Resend signing secret (whsec_...)")
    if not offline_staging and not settings.EMAIL_UNSUBSCRIBE_URL.strip():
        errors.append("Email unsubscribe configuration is required")

    if not settings.TURNSTILE_SITE_KEY.strip() or not settings.TURNSTILE_SECRET_KEY.strip():
        errors.append("TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY are required")
    if not settings.TURNSTILE_ENFORCE:
        errors.append("TURNSTILE_ENFORCE must be true")

    if settings.AI_ALLOW_DETERMINISTIC_FALLBACK:
        errors.append("AI_ALLOW_DETERMINISTIC_FALLBACK must be false in secure environments")
    provider = settings.AI_PROVIDER.strip().lower()
    if not offline_staging and provider in {"fallback", "deterministic"}:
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
