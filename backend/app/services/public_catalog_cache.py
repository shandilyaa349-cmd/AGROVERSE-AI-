"""Bounded, process-local cache for anonymous, approved catalog projections only."""

from collections import OrderedDict
from threading import Lock
from time import monotonic

from sqlalchemy import event
from sqlalchemy.orm import Session


class PublicCatalogCache:
    def __init__(self, ttl_seconds: float = 15, max_entries: int = 128):
        self.ttl = ttl_seconds
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self._generation = 0
        self._lock = Lock()

    def lookup(self, key):
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry[0] > monotonic():
                self._entries.move_to_end(key)
                return entry[1], self._generation
            self._entries.pop(key, None)
            return None, self._generation

    def store(self, key, value: str, generation: int):
        # Bound memory and prevent an in-flight pre-commit read repopulating a cleared cache.
        if len(value) > 2_000_000:
            return
        with self._lock:
            if generation != self._generation:
                return
            self._entries[key] = (monotonic() + self.ttl, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def invalidate(self):
        with self._lock:
            self._generation += 1
            self._entries.clear()


public_catalog_cache = PublicCatalogCache()


@event.listens_for(Session, "after_commit")
def invalidate_public_catalog_after_commit(_session):
    # Includes bulk changes and moderation updates. Other processes expire within the TTL.
    public_catalog_cache.invalidate()


def anonymous_catalog_key(request, auth, db):
    if auth is not None or request.headers.get("authorization") or request.headers.get("cookie"):
        return None
    query = request.url.query
    if len(query) > 2048:
        return None
    return (id(db.get_bind()), request.url.path, query)
