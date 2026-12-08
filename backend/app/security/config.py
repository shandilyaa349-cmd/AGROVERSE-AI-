"""Environment-driven security configuration with safe local defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return float(raw)


@dataclass(slots=True)
class SecuritySettings:
    """Central configuration for rate limits, Turnstile, quotas, uploads, and logging."""

    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    redact_pii_in_logs: bool = field(default_factory=lambda: _env_bool("SECURITY_REDACT_PII", True))

    # Rate limits & concurrency caps
    rate_limit_enabled: bool = field(default_factory=lambda: _env_bool("RATE_LIMIT_ENABLED", True))
    max_concurrent_requests_per_client: int = field(
        default_factory=lambda: _env_int("MAX_CONCURRENT_REQUESTS_PER_CLIENT", 12)
    )
    max_concurrent_ai_jobs_per_tenant: int = field(
        default_factory=lambda: _env_int("MAX_CONCURRENT_AI_JOBS_PER_TENANT", 3)
    )

    # Cloudflare Turnstile (local test mode active when secret key is empty or 'test-mode')
    turnstile_mode: str = field(
        default_factory=lambda: os.getenv("TURNSTILE_MODE", "local_test")
    )  # "local_test", "live", "off"
    turnstile_secret_key: str = field(
        default_factory=lambda: os.getenv("TURNSTILE_SECRET_KEY", "")
    )
    turnstile_siteverify_url: str = field(
        default_factory=lambda: os.getenv(
            "TURNSTILE_SITEVERIFY_URL",
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        )
    )
    turnstile_timeout_seconds: float = field(
        default_factory=lambda: _env_float("TURNSTILE_TIMEOUT_SECONDS", 5.0)
    )
    turnstile_fail_closed: bool = field(
        default_factory=lambda: _env_bool("TURNSTILE_FAIL_CLOSED", True)
    )

    # Per-tenant hard quotas & soft alert thresholds
    default_daily_api_requests_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_DAILY_API_REQUESTS", 5000)
    )
    default_daily_ai_tokens_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_DAILY_AI_TOKENS", 100_000)
    )
    default_daily_ai_jobs_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_DAILY_AI_JOBS", 50)
    )
    default_storage_bytes_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_STORAGE_BYTES", 100 * 1024 * 1024)
    )
    default_daily_uploads_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_DAILY_UPLOADS", 100)
    )
    default_daily_emails_cap: int = field(
        default_factory=lambda: _env_int("QUOTA_DAILY_EMAILS", 50)
    )
    quota_alert_threshold_ratio: float = field(
        default_factory=lambda: _env_float("QUOTA_ALERT_THRESHOLD_RATIO", 0.80)
    )

    # Upload limits
    max_upload_bytes: int = field(
        default_factory=lambda: _env_int("MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    )

    @classmethod
    def from_env(cls) -> "SecuritySettings":
        """Build a fresh SecuritySettings instance from current environment variables."""
        return cls()
