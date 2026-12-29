"""Bounded cache for anonymous, approved catalog projections (Redis-backed with local fallback)."""

import hashlib
from collections import OrderedDict
from threading import Lock
from time import monotonic

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.cache import cache_bump_generation, cache_get, cache_get_generation, cache_set

_REDIS_NAMESPACE = "public_catalog"


class PublicCatalogCache:
    def __init__(self, ttl_seconds: float = 15, max_entries: int = 128):
        self.ttl = ttl_seconds
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self._generation = 0
        self._lock = Lock()

    @staticmethod
    def _redis_key(key, redis_gen: int) -> str:
        raw = repr(key).encode("utf-8", errors="ignore")
        digest = hashlib.sha256(raw).hexdigest()
        return f"agroverse:{_REDIS_NAMESPACE}:v{redis_gen}:{digest}"

    @staticmethod
    def _redis_enabled(settings) -> bool:
        return bool(settings.CACHE_ENABLED and settings.REDIS_URL.strip())

    def lookup(self, key):
        settings = get_settings()
        use_redis = self._redis_enabled(settings)
        redis_gen = cache_get_generation(_REDIS_NAMESPACE) if use_redis else 0
        if use_redis:
            hit = cache_get(self._redis_key(key, redis_gen))
            if hit is not None:
                with self._lock:
                    return hit, (self._generation, redis_gen)
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry[0] > monotonic() and (not use_redis or entry[2] == redis_gen):
                self._entries.move_to_end(key)
                return entry[1], (self._generation, redis_gen)
            self._entries.pop(key, None)
            return None, (self._generation, redis_gen)

    def store(self, key, value: str, generation):
        # Bound memory and prevent an in-flight pre-commit read repopulating a cleared cache.
        if len(value) > 2_000_000:
            return
        local_gen, redis_gen = generation if isinstance(generation, tuple) else (generation, 0)
        settings = get_settings()
        use_redis = self._redis_enabled(settings)
        ttl = settings.PUBLIC_CATALOG_CACHE_TTL_SECONDS if settings.CACHE_ENABLED else 0
        with self._lock:
            if local_gen != self._generation:
                return
        if use_redis and ttl > 0 and cache_get_generation(_REDIS_NAMESPACE) == redis_gen:
            cache_set(self._redis_key(key, redis_gen), value, ttl_seconds=ttl)
        with self._lock:
            if local_gen != self._generation:
                return
            effective_ttl = min(self.ttl, ttl) if ttl > 0 else self.ttl
            self._entries[key] = (monotonic() + effective_ttl, value, redis_gen)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def invalidate(self):
        with self._lock:
            self._generation += 1
            self._entries.clear()
        settings = get_settings()
        if self._redis_enabled(settings):
            cache_bump_generation(_REDIS_NAMESPACE)


public_catalog_cache = PublicCatalogCache()


@event.listens_for(Session, "after_commit")
def invalidate_public_catalog_after_commit(_session):
    # Clears both process-local cache and shared Redis namespace generation.
    public_catalog_cache.invalidate()


def anonymous_catalog_key(request, auth, db):
    if auth is not None or request.headers.get("authorization") or request.headers.get("cookie"):
        return None
    query = request.url.query
    if len(query) > 2048:
        return None
    return (id(db.get_bind()), request.url.path, query)
