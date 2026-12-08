"""Structured JSON logging with request ID correlation and secret/PII redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
_tenant_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("tenant_id", default=None)
_user_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("user_id", default=None)

SENSITIVE_KEY_NAMES = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "client_secret",
        "jwt_secret",
        "access_token",
        "refresh_token",
        "token",
        "id_token",
        "authorization",
        "cookie",
        "set-cookie",
        "api_key",
        "apikey",
        "x-api-key",
        "private_key",
        "turnstile_secret",
        "turnstile_secret_key",
        "resend_api_key",
        "openai_api_key",
        "comtrade_subscription_key",
        "recovery_token",
        "reset_token",
    }
)

PII_KEY_NAMES = frozenset(
    {
        "email",
        "phone",
        "mobile",
        "gstin",
        "pan",
        "iec_number",
        "address",
        "ip",
        "ip_address",
    }
)

_SECRET_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Bearer / JWT tokens
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+"), r"\1[REDACTED_JWT]"),
    (re.compile(r"\beyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]{10,}\b"), "[REDACTED_JWT]"),
    # Database URLs with embedded credentials
    (re.compile(r"(?i)((?:postgres(?:ql)?|mysql|redis|amqp)://[^:\s/]+:)[^@\s]+(@)"), r"\1[REDACTED]\2"),
    # Common provider key prefixes
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{16,}|re_[A-Za-z0-9_]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"), "[REDACTED_KEY]"),
    # Turnstile secret / key-value strings
    (re.compile(r"(?i)((?:password|secret|api_key|token|authorization)\s*[:=]\s*['\"]?)([^\s'\",;}{]+)"), r"\1[REDACTED]"),
)

_EMAIL_PATTERN = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def set_log_context(
    *,
    request_id: str | None = None,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> tuple[contextvars.Token[str | None], contextvars.Token[str | None], contextvars.Token[str | None]]:
    """Bind request, tenant, and user identifiers for the current async/thread context."""
    return (
        _request_id_var.set(request_id),
        _tenant_id_var.set(tenant_id),
        _user_id_var.set(user_id),
    )


def reset_log_context(
    tokens: tuple[contextvars.Token[str | None], contextvars.Token[str | None], contextvars.Token[str | None]]
) -> None:
    """Restore previous contextvar values after a request finishes."""
    req_tok, ten_tok, usr_tok = tokens
    _request_id_var.reset(req_tok)
    _tenant_id_var.reset(ten_tok)
    _user_id_var.reset(usr_tok)


def get_request_id() -> str | None:
    """Return the active request ID from context, if present."""
    return _request_id_var.get()


def _mask_pii_value(value: str) -> str:
    if "@" in value:
        return _EMAIL_PATTERN.sub(r"\1***@\2", value)
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


def redact_text(text: str, *, redact_pii: bool = True) -> str:
    """Scrub secret patterns and optionally mask email/PII fragments from arbitrary text."""
    scrubbed = text
    for pattern, replacement in _SECRET_TEXT_PATTERNS:
        scrubbed = pattern.sub(replacement, scrubbed)
    if redact_pii:
        scrubbed = _EMAIL_PATTERN.sub(r"\1***@\2", scrubbed)
    return scrubbed


def redact_sensitive_data(payload: Any, *, redact_pii: bool = True) -> Any:
    """Recursively redact secrets and optional PII in dicts, lists, and strings."""
    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for key, value in payload.items():
            key_str = str(key)
            key_lower = key_str.lower()
            if key_lower in SENSITIVE_KEY_NAMES or any(
                frag in key_lower for frag in ("secret", "password", "private_key", "auth_token")
            ):
                cleaned[key_str] = "[REDACTED]"
            elif redact_pii and key_lower in PII_KEY_NAMES:
                cleaned[key_str] = _mask_pii_value(str(value)) if value is not None else None
            else:
                cleaned[key_str] = redact_sensitive_data(value, redact_pii=redact_pii)
        return cleaned
    if isinstance(payload, (list, tuple)):
        return [redact_sensitive_data(item, redact_pii=redact_pii) for item in payload]
    if isinstance(payload, str):
        return redact_text(payload, redact_pii=redact_pii)
    return payload


class StructuredLogFormatter(logging.Formatter):
    """JSON log formatter embedding request_id, tenant_id, user_id, and redacted fields."""

    def __init__(self, *, redact_pii: bool = True) -> None:
        super().__init__()
        self.redact_pii = redact_pii

    def format(self, record: logging.LogRecord) -> str:
        """Render a LogRecord as a single-line redacted JSON object."""
        message = redact_text(record.getMessage(), redact_pii=self.redact_pii)
        entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
            "request_id": getattr(record, "request_id", None) or _request_id_var.get(),
            "tenant_id": getattr(record, "tenant_id", None) or _tenant_id_var.get(),
            "user_id": getattr(record, "user_id", None) or _user_id_var.get(),
        }

        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            entry["fields"] = redact_sensitive_data(extra_fields, redact_pii=self.redact_pii)

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            entry["exception"] = redact_text(exc_text, redact_pii=self.redact_pii)

        return json.dumps(entry, default=str)


def configure_structured_logging(level: str = "INFO", *, redact_pii: bool = True) -> logging.Logger:
    """Configure the root agroverse logger with JSON structured formatting."""
    logger = logging.getLogger("agroverse")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    formatter = StructuredLogFormatter(redact_pii=redact_pii)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    else:
        for handler in logger.handlers:
            handler.setFormatter(formatter)
    logger.propagate = False
    return logger
