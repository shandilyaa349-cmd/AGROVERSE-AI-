"""Optional Redis/Upstash cache wrapper with fail-open fallback for public read paths."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

from app.core.config import get_settings

logger = logging.getLogger("agroverse.cache")

_client: Any = None
_client_url: str = ""
_client_unavailable = False


def _get_redis_client() -> Any | None:
    global _client, _client_url, _client_unavailable
    settings = get_settings()
    if not settings.CACHE_ENABLED:
        return None
    url = settings.REDIS_URL.strip()
    if not url:
        return None
    if _client is not None and _client_url == url:
        return _client
    if _client_unavailable and _client_url == url:
        return None
    try:
        import redis  # type: ignore[import-not-found]
    except ImportError:
        _client_url = url
        _client_unavailable = True
        logger.warning("REDIS_URL is configured but the 'redis' package is not installed; using local fallback")
        return None
    try:
        _client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            health_check_interval=30,
        )
        _client_url = url
        _client_unavailable = False
        return _client
    except Exception as exc:
        _client_url = url
        _client_unavailable = True
        logger.warning("Failed to initialize Redis client (%s); using local fallback", type(exc).__name__)
        return None


def reset_cache_client() -> None:
    """Clear cached Redis client state (used by tests and config reloads)."""
    global _client, _client_url, _client_unavailable
    _client = None
    _client_url = ""
    _client_unavailable = False


def is_redis_tls_valid(url: str) -> bool:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if host in {"localhost", "127.0.0.1", "::1"}:
        return parsed.scheme in {"redis", "rediss"}
    return parsed.scheme == "rediss"


def cache_get(key: str) -> str | None:
    client = _get_redis_client()
    if client is None:
        return None
    try:
        val = client.get(key)
        return val if isinstance(val, str) else None
    except Exception as exc:
        logger.warning("Redis GET failed (%s); falling back", type(exc).__name__)
        return None


def cache_set(key: str, value: str, *, ttl_seconds: int) -> bool:
    if ttl_seconds <= 0 or len(value) > 2_000_000:
        return False
    client = _get_redis_client()
    if client is None:
        return False
    try:
        client.set(key, value, ex=ttl_seconds)
        return True
    except Exception as exc:
        logger.warning("Redis SET failed (%s); continuing without cache", type(exc).__name__)
        return False


def cache_bump_generation(namespace: str) -> int | None:
    """Atomically advance a namespace generation key so stale entries expire immediately."""
    client = _get_redis_client()
    if client is None:
        return None
    try:
        return int(client.incr(f"agroverse:{namespace}:gen"))
    except Exception as exc:
        logger.warning("Redis INCR failed (%s); continuing", type(exc).__name__)
        return None


def cache_get_generation(namespace: str) -> int:
    client = _get_redis_client()
    if client is None:
        return 0
    try:
        raw = client.get(f"agroverse:{namespace}:gen")
        return int(raw) if raw else 0
    except Exception:
        return 0


def cache_status() -> str:
    settings = get_settings()
    if not settings.CACHE_ENABLED or not settings.REDIS_URL.strip():
        return "disabled"
    client = _get_redis_client()
    if client is None:
        return "degraded"
    try:
        return "connected" if client.ping() else "degraded"
    except Exception:
        return "degraded"
