"""AGROVERSE AI Security & Reliability package."""

from .config import SecuritySettings
from .logging import (
    StructuredLogFormatter,
    configure_structured_logging,
    get_request_id,
    redact_sensitive_data,
    redact_text,
    reset_log_context,
    set_log_context,
)
from .middleware import SECURITY_RESPONSE_HEADERS, SecurityRuntime, register_security_middleware
from .quotas import (
    QUOTA_METRICS,
    OwnerAlertEvent,
    QuotaExceededError,
    QuotaPolicy,
    QuotaUsage,
    TenantQuotaManager,
)
from .rate_limit import (
    DEFAULT_ROUTE_RULES,
    ConcurrencyLimiter,
    ConcurrencyLimitExceededError,
    RateLimitDecision,
    RateLimitExceededError,
    RateLimitRule,
    SlidingWindowRateLimiter,
    route_bucket_for_path,
)
from .router import router as security_router
from .sanitization import (
    AllowedUploadPolicy,
    UploadValidationError,
    ValidatedUpload,
    render_safe_csv,
    sanitize_csv_cell,
    sanitize_csv_rows,
    sanitize_filename,
    scan_upload_bytes,
    validate_upload,
)
from .secret_scanner import SecretFinding, scan_directory_for_secrets, scan_text_for_secrets
from .turnstile import TurnstileResult, TurnstileVerificationError, TurnstileVerifier

# Contract aliases matching docs/ARCHITECTURE.md
RateLimiter = SlidingWindowRateLimiter
QuotaEnforcer = TenantQuotaManager
redact_log_dict = redact_sensitive_data
RequestContextMiddleware = register_security_middleware

__all__ = [
    "AllowedUploadPolicy",
    "ConcurrencyLimitExceededError",
    "ConcurrencyLimiter",
    "DEFAULT_ROUTE_RULES",
    "OwnerAlertEvent",
    "QUOTA_METRICS",
    "QuotaEnforcer",
    "QuotaExceededError",
    "QuotaPolicy",
    "QuotaUsage",
    "RateLimitDecision",
    "RateLimitExceededError",
    "RateLimitRule",
    "RateLimiter",
    "RequestContextMiddleware",
    "SECURITY_RESPONSE_HEADERS",
    "SecretFinding",
    "SecurityRuntime",
    "SecuritySettings",
    "SlidingWindowRateLimiter",
    "StructuredLogFormatter",
    "TenantQuotaManager",
    "TurnstileResult",
    "TurnstileVerificationError",
    "TurnstileVerifier",
    "UploadValidationError",
    "ValidatedUpload",
    "configure_structured_logging",
    "get_request_id",
    "redact_log_dict",
    "redact_sensitive_data",
    "redact_text",
    "register_security_middleware",
    "render_safe_csv",
    "reset_log_context",
    "route_bucket_for_path",
    "sanitize_csv_cell",
    "sanitize_csv_rows",
    "sanitize_filename",
    "scan_directory_for_secrets",
    "scan_text_for_secrets",
    "scan_upload_bytes",
    "security_router",
    "set_log_context",
    "validate_upload",
]
