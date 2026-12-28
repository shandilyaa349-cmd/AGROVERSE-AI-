"""Local sliding-window and shared PostgreSQL rate-limit controls."""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterator

from sqlalchemy import text


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    """Rate limit threshold for a route category."""

    name: str
    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Result of evaluating a rate-limit bucket."""

    allowed: bool
    rule: RateLimitRule
    remaining: int
    retry_after_seconds: int


class RateLimitExceededError(Exception):
    """Raised when a client or tenant exceeds its sliding-window rate limit."""

    def __init__(self, decision: RateLimitDecision) -> None:
        self.decision = decision
        super().__init__(
            f"Rate limit exceeded for '{decision.rule.name}' "
            f"(limit={decision.rule.limit}/{decision.rule.window_seconds}s)."
        )


class ConcurrencyLimitExceededError(Exception):
    """Raised when a client or tenant exceeds its active concurrent request/job cap."""

    def __init__(self, scope: str, max_concurrent: int) -> None:
        self.scope = scope
        self.max_concurrent = max_concurrent
        super().__init__(f"Concurrency limit exceeded for '{scope}' (max={max_concurrent}).")


DEFAULT_ROUTE_RULES: dict[str, RateLimitRule] = {
    "signup": RateLimitRule(name="signup", limit=10, window_seconds=3600),
    "login": RateLimitRule(name="login", limit=20, window_seconds=300),
    "recovery": RateLimitRule(name="recovery", limit=5, window_seconds=900),
    "verification_request": RateLimitRule(name="verification_request", limit=5, window_seconds=900),
    "verification_confirm": RateLimitRule(name="verification_confirm", limit=5, window_seconds=900),
    "sensitive": RateLimitRule(name="sensitive", limit=5, window_seconds=900),
    "search": RateLimitRule(name="search", limit=120, window_seconds=60),
    "rfq": RateLimitRule(name="rfq", limit=30, window_seconds=600),
    "upload": RateLimitRule(name="upload", limit=20, window_seconds=600),
    "messaging": RateLimitRule(name="messaging", limit=60, window_seconds=60),
    "ai_job": RateLimitRule(name="ai_job", limit=15, window_seconds=600),
    "outreach_discover": RateLimitRule(name="outreach_discover", limit=15, window_seconds=600),
    "export": RateLimitRule(name="export", limit=20, window_seconds=600),
    "billing_checkout": RateLimitRule(name="billing_checkout", limit=10, window_seconds=600),
    "support_assistant": RateLimitRule(name="support_assistant", limit=20, window_seconds=60),
    "samples": RateLimitRule(name="samples", limit=20, window_seconds=600),
    "default": RateLimitRule(name="default", limit=240, window_seconds=60),
}


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter with injectable clock for deterministic tests."""

    def __init__(
        self,
        rules: dict[str, RateLimitRule] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._rules: dict[str, RateLimitRule] = dict(DEFAULT_ROUTE_RULES)
        if rules:
            self._rules.update(rules)
        self._clock = clock
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def get_rule(self, bucket_name: str) -> RateLimitRule:
        """Return configured RateLimitRule for bucket_name or fallback to default."""
        return self._rules.get(bucket_name, self._rules["default"])

    def set_rule(self, rule: RateLimitRule) -> None:
        """Add or override a named rate-limit rule."""
        with self._lock:
            self._rules[rule.name] = rule

    def check(self, key: str, bucket_name: str = "default", *, cost: int = 1) -> RateLimitDecision:
        """Evaluate and consume `cost` tokens for `(bucket_name, key)`."""
        if cost <= 0:
            raise ValueError("cost must be positive")
        rule = self.get_rule(bucket_name)
        now = self._clock()
        cutoff = now - rule.window_seconds
        composite_key = f"{rule.name}:{key}"

        with self._lock:
            entries = self._buckets[composite_key]
            while entries and entries[0] <= cutoff:
                entries.popleft()

            if len(entries) + cost > rule.limit:
                oldest = entries[0] if entries else now
                retry_after = max(1, int((oldest + rule.window_seconds) - now) + 1)
                return RateLimitDecision(
                    allowed=False,
                    rule=rule,
                    remaining=max(0, rule.limit - len(entries)),
                    retry_after_seconds=retry_after,
                )

            for _ in range(cost):
                entries.append(now)
            remaining = max(0, rule.limit - len(entries))
            return RateLimitDecision(
                allowed=True,
                rule=rule,
                remaining=remaining,
                retry_after_seconds=0,
            )

    def enforce(self, key: str, bucket_name: str = "default", *, cost: int = 1) -> RateLimitDecision:
        """Consume rate-limit capacity or raise RateLimitExceededError."""
        decision = self.check(key, bucket_name, cost=cost)
        if not decision.allowed:
            raise RateLimitExceededError(decision)
        return decision

    def reset(self, key: str | None = None) -> None:
        """Clear rate-limit history for one key prefix or all keys."""
        with self._lock:
            if key is None:
                self._buckets.clear()
                return
            to_delete = [k for k in self._buckets if k.endswith(f":{key}")]
            for k in to_delete:
                del self._buckets[k]


class DatabaseRateLimiter:
    """Atomic fixed-window limiter shared by all app/Worker instances."""

    def __init__(self, rules: dict[str, RateLimitRule] | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self._rules = {**DEFAULT_ROUTE_RULES, **(rules or {})}
        self._clock = clock

    def check(self, key: str, bucket_name: str = "default", *, cost: int = 1) -> RateLimitDecision:
        if cost <= 0:
            raise ValueError("cost must be positive")
        from app.core.database import SessionLocal

        rule = self._rules.get(bucket_name, self._rules["default"])
        now = int(self._clock())
        window_start = now - now % rule.window_seconds
        identity_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
        with SessionLocal.begin() as db:
            hits = db.execute(text("""
                INSERT INTO api_rate_limit_windows
                    (bucket, identity_hash, window_start, hits, expires_at)
                VALUES (:bucket, :identity_hash, :window_start, :cost,
                        to_timestamp(:expires_epoch))
                ON CONFLICT (bucket, identity_hash, window_start)
                DO UPDATE SET hits = api_rate_limit_windows.hits + EXCLUDED.hits
                WHERE api_rate_limit_windows.hits + EXCLUDED.hits <= :max_hits
                RETURNING hits
            """), {
                "bucket": rule.name,
                "identity_hash": identity_hash,
                "window_start": window_start,
                "cost": cost,
                "expires_epoch": window_start + rule.window_seconds,
                "max_hits": rule.limit,
            }).scalar_one_or_none()
        return RateLimitDecision(
            allowed=hits is not None,
            rule=rule,
            remaining=max(0, rule.limit - int(hits)) if hits is not None else 0,
            retry_after_seconds=0 if hits is not None else max(1, window_start + rule.window_seconds - now),
        )


def prune_rate_limit_windows() -> None:
    """Bound the shared counter table during the existing Worker cron tick."""
    from app.core.database import SessionLocal

    with SessionLocal.begin() as db:
        db.execute(text("DELETE FROM api_rate_limit_windows WHERE expires_at < :cutoff"),
                   {"cutoff": datetime.now(timezone.utc)})


class ConcurrencyLimiter:
    """Thread-safe active-slot limiter preventing concurrency floods per client/tenant."""

    def __init__(self, default_max_concurrent: int = 12) -> None:
        self._default_max = default_max_concurrent
        self._active: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def acquire(self, scope_key: str, max_concurrent: int | None = None) -> None:
        """Acquire a concurrency slot or raise ConcurrencyLimitExceededError."""
        cap = max_concurrent if max_concurrent is not None else self._default_max
        with self._lock:
            current = self._active[scope_key]
            if current >= cap:
                raise ConcurrencyLimitExceededError(scope_key, cap)
            self._active[scope_key] = current + 1

    def release(self, scope_key: str) -> None:
        """Release a previously acquired concurrency slot."""
        with self._lock:
            current = self._active.get(scope_key, 0)
            if current <= 1:
                self._active.pop(scope_key, None)
            else:
                self._active[scope_key] = current - 1

    def active_count(self, scope_key: str) -> int:
        """Return current active slot count for scope_key."""
        with self._lock:
            return self._active.get(scope_key, 0)

    @contextmanager
    def slot(self, scope_key: str, max_concurrent: int | None = None) -> Iterator[None]:
        """Context manager guaranteeing release of a concurrency slot."""
        self.acquire(scope_key, max_concurrent=max_concurrent)
        try:
            yield
        finally:
            self.release(scope_key)


def route_bucket_for_path(path: str, method: str = "GET") -> str:
    """Map an API path and HTTP method to a rate-limit rule bucket."""
    normalized = path.lower()
    m = method.upper()
    is_write = m not in {"GET", "HEAD", "OPTIONS"}

    # Auth and account security routes
    if "/auth/register" in normalized or "/auth/signup" in normalized:
        return "signup"
    if "/auth/login" in normalized or "/auth/token" in normalized:
        return "login"
    if "/auth/verify-email/confirm" in normalized:
        return "verification_confirm"
    if "/auth/verify-email" in normalized:
        return "verification_request"
    if "/auth/recover" in normalized or "/auth/reset" in normalized:
        return "recovery"
    if "/auth/refresh" in normalized:
        return "login"

    # Keep Stripe webhooks on default so legitimate retry bursts are not throttled
    # before HMAC signature verification runs.
    if normalized.endswith("/billing/webhooks/stripe"):
        return "default"
    if normalized.endswith("/billing/checkout") and m == "POST":
        return "billing_checkout"

    # Sensitive credential / privacy operations
    if "/privacy/requests" in normalized and m == "POST":
        return "sensitive"
    if normalized.endswith("/api/ask/vault") and m == "POST":
        return "sensitive"

    # Uploads and document ingestion (must precede broad /products search rule)
    if (
        "/upload" in normalized
        or ("/evidence" in normalized and m == "POST")
        or ("/products/" in normalized and normalized.endswith("/media") and m == "POST")
        or ("/support/requests/" in normalized and normalized.endswith("/attachments") and m == "POST")
        or (normalized.endswith("/api/ask/documents") and m == "POST")
        or (normalized.endswith("/api/ask/drive/import") and m == "POST")
        or ("/api/ask/documents/" in normalized and normalized.endswith("/reindex") and m == "POST")
    ):
        return "upload"

    # Public/unauthenticated support retrieval and sample order creation
    if normalized.endswith("/support/assistant") and m == "POST":
        return "support_assistant"
    if normalized.endswith("/samples") and m == "POST":
        return "samples"

    if "/export" in normalized:
        return "export"
    if "/rfq" in normalized and m == "POST" and "/ai-providers/" not in normalized:
        return "rfq"
    if ("/messages" in normalized or "/inquiries" in normalized) and m == "POST" and "/api/ask/" not in normalized:
        return "messaging"
    if "/outreach/discover" in normalized and m == "POST":
        return "outreach_discover"

    # Expensive AI, provider test, browser, and monitor execution routes
    if (
        (("/trade-ai" in normalized or "/research" in normalized) and is_write)
        or ("/ai-providers/" in normalized and (normalized.endswith("/test") or normalized.endswith("/rfq-draft")) and m == "POST")
        or ("/ai-workspace/runs" in normalized and m == "POST" and not normalized.endswith("/cancel") and not normalized.endswith("/save-report"))
        or (normalized.endswith("/ai-routing/preview") and m == "POST")
        or (normalized.endswith("/ai-routing/comparisons/preview") and m == "POST")
        or (normalized.endswith("/api/ask/jobs") and m == "POST")
        or ("/api/ask/jobs/" in normalized and normalized.endswith("/retry") and m == "POST")
        or ("/api/ask/conversations/" in normalized and normalized.endswith("/messages") and m == "POST")
        or (normalized.endswith("/api/ask/browser/sessions") and m == "POST")
        or ("/api/ask/browser/sessions/" in normalized and normalized.endswith("/action") and m == "POST")
        or ("/api/ask/monitors/" in normalized and normalized.endswith("/run") and m == "POST")
        or (normalized.endswith("/api/ask/providers/tinyfish/test-connection") and m == "POST")
    ):
        return "ai_job"

    if "/search" in normalized or "/products" in normalized or "/companies" in normalized:
        return "search"
    return "default"
