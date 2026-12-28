"""Optional Sentry error tracking and SQLAlchemy slow-query warning hooks."""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.core.config import get_settings

logger = logging.getLogger("agroverse.observability")

_sentry_initialized = False
_slow_query_registered = False

_SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key", "x-turnstile-token"}


def _scrub_sentry_event(event_data: Any, _hint: Any) -> Any:
    if isinstance(event_data, dict):
        req = event_data.get("request")
        if isinstance(req, dict):
            headers = req.get("headers")
            if isinstance(headers, dict):
                req["headers"] = {
                    k: ("[REDACTED]" if k.lower() in _SENSITIVE_HEADERS else v)
                    for k, v in headers.items()
                }
            req.pop("cookies", None)
    return event_data


def init_observability() -> bool:
    """Initialize Sentry when SENTRY_DSN is set and sentry-sdk is installed. Safe no-op otherwise."""
    global _sentry_initialized
    if _sentry_initialized:
        return True
    settings = get_settings()
    dsn = settings.SENTRY_DSN.strip()
    if not dsn:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; continuing without Sentry")
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=settings.APP_ENV,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,
        before_send=_scrub_sentry_event,
    )
    _sentry_initialized = True
    logger.info("Sentry observability initialized for environment=%s", settings.APP_ENV)
    return True


def register_slow_query_logger(engine: Engine) -> None:
    """Log query hash + duration (never bound parameters) when execution exceeds threshold."""
    global _slow_query_registered
    if _slow_query_registered:
        return

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, _cursor, _statement, _parameters, _context, _executemany):
        conn.info["_query_start"] = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, _cursor, statement, _parameters, _context, _executemany):
        started = conn.info.pop("_query_start", None)
        if started is None:
            return
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        threshold = get_settings().SLOW_QUERY_THRESHOLD_MS
        if threshold > 0 and elapsed_ms >= threshold:
            digest = hashlib.sha256((statement or "").encode("utf-8", errors="ignore")).hexdigest()[:12]
            op = (statement or "").strip().split(" ", 1)[0].upper()[:16]
            logger.warning(
                "Slow SQL query detected",
                extra={"query_op": op, "query_hash": digest, "duration_ms": round(elapsed_ms, 2)},
            )

    _slow_query_registered = True
