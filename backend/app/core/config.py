from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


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
    BACKEND_PORT: int = 8000
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001"

    DATABASE_URL: str = (
        "postgresql+psycopg2://agroverse:agroverse_dev_pass@127.0.0.1:5439/agroverse_db"
    )
    DATABASE_ADMIN_URL: str = (
        "postgresql+psycopg2://agro_admin:agroverse_admin_pass@127.0.0.1:5439/agroverse_db"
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
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB

    EMAIL_BACKEND: str = "local_inbox"
    LOCAL_EMAIL_INBOX_PATH: str = "./storage_data/email_inbox"
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "no-reply@agroverse.example"

    TURNSTILE_SITE_KEY: str = ""
    TURNSTILE_SECRET_KEY: str = ""
    TURNSTILE_ENFORCE: bool = False

    AI_PROVIDER: str = "fallback"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    SEARXNG_BASE_URL: str = ""
    OPENAI_COMPAT_BASE_URL: str = ""
    OPENAI_COMPAT_API_KEY: str = ""
    OPENAI_COMPAT_MODEL: str = ""

    # Section 7 Optional Integrations, Plugins & MCP (disabled by default)
    ASK_OPTIONAL_INTEGRATIONS_ENABLED: bool = False
    ASK_MCP_CLIENT_ENABLED: bool = False
    ASK_MCP_SERVER_ENABLED: bool = False
    VAULT_MASTER_KEY: str = ""
    ASK_BROWSER_MAX_TIMEOUT_MINUTES: int = 60
    ASK_FETCH_MAX_URLS: int = 10

    UN_COMTRADE_API_KEY: str = ""
    FAOSTAT_API_BASE_URL: str = "https://fenixservices.fao.org/faostat/api/v1/en"

    DEFAULT_ORG_AI_DAILY_BUDGET: int = 50
    DEFAULT_ORG_UPLOAD_BYTES_CAP: int = 100 * 1024 * 1024  # 100 MB

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
