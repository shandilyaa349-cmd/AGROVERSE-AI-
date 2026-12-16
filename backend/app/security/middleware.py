"""FastAPI/Starlette security middleware, headers, request IDs, and route dependencies."""

from __future__ import annotations

import ipaddress
import logging
import os
import time
import uuid
from typing import Any, Awaitable, Callable

from .config import SecuritySettings
from .logging import reset_log_context, set_log_context
from .quotas import QuotaExceededError, TenantQuotaManager
from .rate_limit import (
    DEFAULT_ROUTE_RULES,
    ConcurrencyLimiter,
    ConcurrencyLimitExceededError,
    DatabaseRateLimiter,
    RateLimitExceededError,
    RateLimitRule,
    SlidingWindowRateLimiter,
    route_bucket_for_path,
)
from .turnstile import TurnstileVerificationError, TurnstileVerifier

logger = logging.getLogger("agroverse.security.middleware")

SECURITY_RESPONSE_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "X-XSS-Protection": "0",
}


class SecurityRuntime:
    """Shared container holding initialized rate limiter, concurrency caps, Turnstile, and quotas."""

    def __init__(self, settings: SecuritySettings | None = None) -> None:
        self.settings = settings or SecuritySettings.from_env()
        env_name = self.settings.environment.strip().lower()
        if os.environ.get("AGROVERSE_WORKER_RUNTIME") == "1" or env_name in {"staging", "production"}:
            self.rate_limiter = DatabaseRateLimiter()
        else:
            dev_rules = (
                {
                    name: RateLimitRule(
                        name=rule.name,
                        limit=rule.limit * 5,
                        window_seconds=rule.window_seconds,
                    )
                    for name, rule in DEFAULT_ROUTE_RULES.items()
                }
                if env_name == "development"
                else None
            )
            self.rate_limiter = SlidingWindowRateLimiter(rules=dev_rules)
        self.concurrency_limiter = ConcurrencyLimiter(
            default_max_concurrent=self.settings.max_concurrent_requests_per_client
        )
        self.turnstile = TurnstileVerifier(
            mode=self.settings.turnstile_mode,
            secret_key=self.settings.turnstile_secret_key,
            siteverify_url=self.settings.turnstile_siteverify_url,
            timeout_seconds=self.settings.turnstile_timeout_seconds,
            fail_closed=self.settings.turnstile_fail_closed,
        )
        from .quotas import QuotaPolicy

        self.quotas = TenantQuotaManager(
            default_policy=QuotaPolicy(
                daily_api_requests=self.settings.default_daily_api_requests_cap,
                daily_ai_tokens=self.settings.default_daily_ai_tokens_cap,
                daily_ai_jobs=self.settings.default_daily_ai_jobs_cap,
                storage_bytes=self.settings.default_storage_bytes_cap,
                daily_uploads=self.settings.default_daily_uploads_cap,
                daily_emails=self.settings.default_daily_emails_cap,
                alert_threshold_ratio=self.settings.quota_alert_threshold_ratio,
            )
        )


def client_identity_from_request(request: Any) -> str:
    """Derive a stable rate-limit key from authenticated user/tenant or client IP."""
    path = getattr(getattr(request, "url", None), "path", "").lower()
    public_auth = any(part in path for part in (
        "/auth/login", "/auth/register", "/auth/recovery", "/auth/verify-email", "/auth/refresh",
    ))
    state = getattr(request, "state", None)
    user_id = getattr(state, "user_id", None) if state is not None else None
    if user_id and not public_auth:
        return f"user:{user_id}"
    headers = getattr(request, "headers", None)
    auth_header = headers.get("authorization", "") if headers is not None else ""
    if not public_auth and isinstance(auth_header, str) and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            try:
                from app.core.security import decode_jwt_token

                payload = decode_jwt_token(token, expected_type="access")
                sub = payload.get("sub")
                if sub:
                    return f"user:{sub}"
            except Exception:
                pass
    if os.environ.get("AGROVERSE_WORKER_RUNTIME") == "1":
        # Cloudflare sets this header at the edge. X-Forwarded-For is caller-controlled.
        edge_ip = headers.get("cf-connecting-ip", "") if headers is not None else ""
        try:
            return f"ip:{ipaddress.ip_address(edge_ip)}"
        except ValueError:
            return "ip:unknown"
    client = getattr(request, "client", None)
    host = getattr(client, "host", None) if client is not None else None
    try:
        return f"ip:{ipaddress.ip_address(host)}"
    except (ValueError, TypeError):
        return "ip:unknown"


def register_security_middleware(app: Any, runtime: SecurityRuntime | None = None) -> SecurityRuntime:
    """Attach request IDs, structured access logging, security headers, rate limits, and exception handlers."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    sec = runtime or SecurityRuntime()
    app.state.security_runtime = sec

    @app.exception_handler(RateLimitExceededError)
    async def _rate_limit_handler(_request: Request, exc: RateLimitExceededError) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={"detail": str(exc), "code": "rate_limit_exceeded"},
            headers={"Retry-After": str(exc.decision.retry_after_seconds)},
        )

    @app.exception_handler(ConcurrencyLimitExceededError)
    async def _concurrency_handler(_request: Request, exc: ConcurrencyLimitExceededError) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={"detail": str(exc), "code": "concurrency_limit_exceeded"},
            headers={"Retry-After": "2"},
        )

    @app.exception_handler(QuotaExceededError)
    async def _quota_handler(_request: Request, exc: QuotaExceededError) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "detail": str(exc),
                "code": "quota_exceeded",
                "metric": exc.metric,
                "used": exc.used,
                "cap": exc.cap,
            },
        )

    @app.exception_handler(TurnstileVerificationError)
    async def _turnstile_handler(_request: Request, exc: TurnstileVerificationError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": str(exc),
                "code": "turnstile_failed",
                "reason": exc.result.reason,
            },
        )

    @app.middleware("http")
    async def _security_http_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Any]]
    ) -> Any:
        supplied_id = request.headers.get("x-request-id", "")
        try:
            request_id = str(uuid.UUID(supplied_id)) if len(supplied_id) == 36 else str(uuid.uuid4())
        except ValueError:
            request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        client_key = client_identity_from_request(request)
        tokens = set_log_context(
            request_id=request_id,
            tenant_id=getattr(request.state, "tenant_id", None),
            user_id=getattr(request.state, "user_id", None),
        )
        started = time.perf_counter()
        response_status = 500

        try:
            if sec.settings.rate_limit_enabled and request.url.path not in {"/health", "/healthz", "/readyz", "/ready", "/api/v1/health", "/api/v1/ready"}:
                bucket = route_bucket_for_path(request.url.path, request.method)
                try:
                    decision = sec.rate_limiter.check(client_key, bucket)
                except Exception:
                    response_status = 503
                    logger.exception("Shared rate limiter unavailable")
                    return JSONResponse(status_code=503,
                                        content={"detail": "Request protection temporarily unavailable.", "code": "rate_limit_unavailable"},
                                        headers={"X-Request-ID": request_id, **SECURITY_RESPONSE_HEADERS})
                if not decision.allowed:
                    response_status = 429
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded.", "code": "rate_limit_exceeded"},
                        headers={
                            "X-Request-ID": request_id,
                            "Retry-After": str(decision.retry_after_seconds),
                            **SECURITY_RESPONSE_HEADERS,
                        },
                    )

            with sec.concurrency_limiter.slot(client_key):
                response = await call_next(request)
                response_status = response.status_code
        except ConcurrencyLimitExceededError:
            response_status = 429
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many concurrent requests.", "code": "concurrency_limit_exceeded"},
                headers={
                    "X-Request-ID": request_id,
                    "Retry-After": "2",
                    **SECURITY_RESPONSE_HEADERS,
                },
            )
        finally:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            route = request.scope.get("route")
            from app.services.performance_metrics import record_request
            record_request(request.method, getattr(route, "path", "[unmatched]"), response_status, elapsed_ms)
            log = logger.warning if response_status in {401, 403, 429} else logger.info
            log(
                "Security request rejected" if response_status in {401, 403, 429} else "HTTP request processed",
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "route": getattr(route, "path", "[unmatched]"),
                        "status": response_status,
                        "duration_ms": elapsed_ms,
                    }
                },
            )
            reset_log_context(tokens)

        response.headers["X-Request-ID"] = request_id
        for hdr, val in SECURITY_RESPONSE_HEADERS.items():
            response.headers.setdefault(hdr, val)
        return response

    return sec
