"""Base contracts and resilient HTTP infrastructure for company intelligence providers.

Invariants:
- Never bypass authentication, CAPTCHAs, robots.txt, or source rate limits.
- Never fabricate company details, contacts, or verification states.
- Enforce SSRF protection via `app.security.ask_guards.validate_public_url`.
- Always attach provenance (`EvidenceRef`) and explicit `VerificationState`.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from app.core.config import get_settings
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.services.cache import cache_get, cache_set

VerificationState = Literal["verified", "estimated", "unverified", "unavailable"]
ProviderHealth = Literal["available", "preview", "unavailable", "degraded"]

_MEMORY_CACHE_MAX = 256


@dataclass(frozen=True)
class EvidenceRef:
    source_id: str
    source_name: str
    url: str
    retrieved_at: str
    license_note: str = ""
    snippet: str = ""
    state: VerificationState = "verified"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProviderCapabilities:
    company_search: bool = False
    company_verify: bool = False
    trade_stats: bool = False
    public_contacts: bool = False


@dataclass(frozen=True)
class ProviderStatus:
    provider_id: str
    name: str
    status: ProviderHealth
    configured: bool
    keyless: bool
    license_note: str
    official_docs_url: str
    reason: str
    capabilities: ProviderCapabilities
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["capabilities"] = asdict(self.capabilities)
        return data


@dataclass
class CompanyCandidate:
    name: str
    country: str | None = None
    jurisdiction: str | None = None
    registration_number: str | None = None
    lei: str | None = None
    cik: str | None = None
    iec: str | None = None
    gstin: str | None = None
    apeda_rcmc: str | None = None
    website: str | None = None
    address: str | None = None
    entity_status: str | None = None
    role_hint: str | None = None  # buyer | supplier | importer | exporter | company
    source_type: Literal["internal", "external"] = "external"
    verification_state: VerificationState = "unverified"
    confidence_score: float = 0.0
    public_emails: list[str] = field(default_factory=list)
    public_phones: list[str] = field(default_factory=list)
    commodities: list[str] = field(default_factory=list)
    identifiers: dict[str, str] = field(default_factory=dict)
    evidence: list[EvidenceRef] = field(default_factory=list)
    raw_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "country": self.country,
            "jurisdiction": self.jurisdiction,
            "registration_number": self.registration_number,
            "lei": self.lei,
            "cik": self.cik,
            "iec": self.iec,
            "gstin": self.gstin,
            "apeda_rcmc": self.apeda_rcmc,
            "website": self.website,
            "address": self.address,
            "entity_status": self.entity_status,
            "role_hint": self.role_hint,
            "source_type": self.source_type,
            "verification_state": self.verification_state,
            "confidence_score": round(float(self.confidence_score), 2),
            "public_emails": list(self.public_emails),
            "public_phones": list(self.public_phones),
            "commodities": list(self.commodities),
            "identifiers": dict(self.identifiers),
            "evidence": [ev.to_dict() for ev in self.evidence],
            "raw_summary": dict(self.raw_summary),
        }


@dataclass
class ProviderQueryResult:
    provider_id: str
    status: VerificationState
    candidates: list[CompanyCandidate] = field(default_factory=list)
    trade_rows: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[EvidenceRef] = field(default_factory=list)
    message: str = ""
    from_cache: bool = False
    http_status: int | None = None
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.status,
            "candidates": [c.to_dict() for c in self.candidates],
            "trade_rows": list(self.trade_rows),
            "evidence": [e.to_dict() for e in self.evidence],
            "message": self.message,
            "from_cache": self.from_cache,
            "http_status": self.http_status,
            "elapsed_ms": round(self.elapsed_ms, 2),
        }


class _TokenBucket:
    """Thread-safe minimum-interval rate limiter per provider."""

    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval = max(0.0, min_interval_seconds)
        self._last = 0.0
        self._lock = threading.Lock()

    def allow_or_wait(self, max_wait: float = 1.5) -> bool:
        with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last)
            if wait <= 0:
                self._last = now
                return True
            if wait > max_wait:
                return False
            time.sleep(wait)
            self._last = time.monotonic()
            return True


_mem_cache: OrderedDict[str, tuple[float, str]] = OrderedDict()
_mem_cache_lock = threading.Lock()


def intel_cache_get(key: str) -> dict[str, Any] | None:
    raw = cache_get(key)
    if raw is None:
        with _mem_cache_lock:
            item = _mem_cache.get(key)
            if item is not None:
                expires_at, cached_raw = item
                if time.monotonic() < expires_at:
                    _mem_cache.move_to_end(key)
                    raw = cached_raw
                else:
                    del _mem_cache[key]
    if raw is None:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def intel_cache_set(key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    try:
        raw = json.dumps(payload, default=str)
    except (TypeError, ValueError):
        return
    cache_set(key, raw, ttl_seconds=ttl_seconds)
    with _mem_cache_lock:
        _mem_cache[key] = (time.monotonic() + ttl_seconds, raw)
        _mem_cache.move_to_end(key)
        while len(_mem_cache) > _MEMORY_CACHE_MAX:
            _mem_cache.popitem(last=False)


def clear_intel_cache() -> None:
    with _mem_cache_lock:
        _mem_cache.clear()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _cache_key(provider_id: str, op: str, params: dict[str, Any]) -> str:
    digest = hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]
    return f"company_intel:{provider_id}:{op}:{digest}"


class BaseIntelProvider:
    """Base adapter providing SSRF protection, retries, rate limiting, and TTL caching."""

    provider_id: str = "base"
    name: str = "Base Provider"
    keyless: bool = False
    license_note: str = "Review provider terms before commercial redistribution."
    official_docs_url: str = ""
    capabilities: ProviderCapabilities = ProviderCapabilities()
    min_request_interval_seconds: float = 0.25
    max_retries: int = 2
    default_cache_ttl_seconds: int = 900

    def __init__(self) -> None:
        self._limiter = _TokenBucket(self.min_request_interval_seconds)

    def is_configured(self) -> bool:
        return self.keyless

    def is_live_enabled(self) -> bool:
        settings = get_settings()
        return bool(
            getattr(settings, "COMPANY_INTEL_LIVE_ENABLED", True)
            and not getattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
        )

    def _timeout(self) -> float:
        settings = get_settings()
        return float(getattr(settings, "COMPANY_INTEL_REQUEST_TIMEOUT_SECONDS", 8.0))

    def _cache_ttl(self) -> int:
        settings = get_settings()
        return int(getattr(settings, "COMPANY_INTEL_CACHE_TTL_SECONDS", self.default_cache_ttl_seconds))

    def get_status(self) -> ProviderStatus:
        configured = self.is_configured()
        status: ProviderHealth = "available" if configured else "unavailable"
        reason = (
            "Configured and ready."
            if configured
            else "Missing required API key or resource configuration."
        )
        if configured and not self.is_live_enabled():
            status = "unavailable"
            reason = "Outbound company intelligence requests are disabled by configuration."
        return ProviderStatus(
            provider_id=self.provider_id,
            name=self.name,
            status=status,
            configured=configured,
            keyless=self.keyless,
            license_note=self.license_note,
            official_docs_url=self.official_docs_url,
            reason=reason,
            capabilities=self.capabilities,
            checked_at=_utc_now_iso(),
        )

    def _http_get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        client: httpx.Client | None = None,
    ) -> httpx.Response:
        # Strict SSRF guard before every outbound request.
        validate_public_url(url)
        if not self._limiter.allow_or_wait():
            raise RuntimeError(f"Rate limit reached for provider '{self.provider_id}'.")

        req_headers = {"Accept": "application/json", **(headers or {})}
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                if client is not None:
                    resp = client.get(url, params=params, headers=req_headers, auth=auth, timeout=self._timeout())
                else:
                    with httpx.Client(follow_redirects=False, timeout=self._timeout()) as own:
                        resp = own.get(url, params=params, headers=req_headers, auth=auth)
                if resp.status_code in {429, 502, 503, 504} and attempt < self.max_retries:
                    time.sleep(0.35 * (attempt + 1))
                    continue
                return resp
            except (httpx.TimeoutException, httpx.TransportError, SSRFBlockedError) as exc:
                last_exc = exc
                if isinstance(exc, SSRFBlockedError) or attempt >= self.max_retries:
                    raise
                time.sleep(0.35 * (attempt + 1))
        assert last_exc is not None
        raise last_exc

    def search_companies(
        self,
        query: str,
        *,
        country: str | None = None,
        limit: int = 10,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        return ProviderQueryResult(
            provider_id=self.provider_id,
            status="unavailable",
            message=f"{self.name} does not support company search.",
        )

    def verify_company(
        self,
        *,
        name: str | None = None,
        identifier: str | None = None,
        identifier_type: str | None = None,
        country: str | None = None,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        return ProviderQueryResult(
            provider_id=self.provider_id,
            status="unavailable",
            message=f"{self.name} does not support company verification.",
        )

    def get_trade_stats(
        self,
        *,
        hs_code: str,
        reporter: str,
        partner: str,
        period: str,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        return ProviderQueryResult(
            provider_id=self.provider_id,
            status="unavailable",
            message=f"{self.name} does not support trade statistics.",
        )

    def discover_public_contacts(
        self,
        *,
        website_url: str,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        return ProviderQueryResult(
            provider_id=self.provider_id,
            status="unavailable",
            message=f"{self.name} does not support public contact discovery.",
        )

    def _run_cached(
        self,
        op: str,
        params: dict[str, Any],
        fn: Any,
    ) -> ProviderQueryResult:
        key = _cache_key(self.provider_id, op, params)
        cached = intel_cache_get(key)
        if cached is not None:
            return ProviderQueryResult(
                provider_id=self.provider_id,
                status=cached.get("status", "unverified"),
                candidates=[
                    CompanyCandidate(
                        **{
                            **{k: v for k, v in c.items() if k != "evidence"},
                            "evidence": [EvidenceRef(**e) for e in c.get("evidence", [])],
                        }
                    )
                    for c in cached.get("candidates", [])
                ],
                trade_rows=cached.get("trade_rows", []),
                evidence=[EvidenceRef(**e) for e in cached.get("evidence", [])],
                message=cached.get("message", ""),
                from_cache=True,
                http_status=cached.get("http_status"),
                elapsed_ms=0.0,
            )
        t0 = time.perf_counter()
        result: ProviderQueryResult = fn()
        result.elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if result.status in {"verified", "estimated", "unverified"}:
            intel_cache_set(key, result.to_dict(), self._cache_ttl())
        return result
