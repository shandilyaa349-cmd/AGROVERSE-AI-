"""Optional TinyFish web adapter for ASK.

TinyFish is deliberately opt-in. ASK remains local-first unless both
``ASK_OPTIONAL_INTEGRATIONS_ENABLED`` and ``TINYFISH_ENABLED`` are true and a
server-side ``TINYFISH_API_KEY`` is present. The adapter only maps the public
Search and Fetch contracts into ASK's evidence-safe schemas; it never exposes
the API key to the browser and never turns cloud failures into synthetic data.
"""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlparse

import httpx

from app.security.ask_guards import (
    DEFAULT_MAX_FETCH_BYTES,
    enforce_response_byte_cap,
    validate_fetch_batch,
    validate_public_url,
    wrap_untrusted_content,
)

from .schemas import (
    FetchRequest,
    FetchResponse,
    FetchUrlResult,
    SearchRequest,
    SearchResponse,
    SearchResultItem,
    utc_now,
)
from .sourcing_sources import directory_source


class TinyFishProviderError(RuntimeError):
    """Raised when TinyFish cannot produce a valid provider response."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class TinyFishClient:
    """Small, synchronous client for TinyFish Search, Fetch and lifecycle APIs."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        enabled: bool | None = None,
        timeout_seconds: float | None = None,
        search_url: str | None = None,
        fetch_url: str | None = None,
        browser_url: str | None = None,
        research_url: str | None = None,
    ) -> None:
        # Read the application settings lazily so `.env` values work in the
        # API process while unit tests can still inject environment variables.
        try:
            from app.core.config import get_settings

            settings = get_settings()
        except Exception:  # pragma: no cover - defensive for isolated imports
            settings = None

        def setting(name: str, default: Any) -> Any:
            env_value = os.getenv(name)
            if env_value is not None:
                return env_value
            return getattr(settings, name, default) if settings is not None else default

        self.api_key = (api_key if api_key is not None else str(setting("TINYFISH_API_KEY", ""))).strip()
        self.enabled = (
            _env_bool("TINYFISH_ENABLED")
            if enabled is None and os.getenv("TINYFISH_ENABLED") is not None
            else (bool(getattr(settings, "TINYFISH_ENABLED", False)) if enabled is None else enabled)
        )
        self.optional_integrations_enabled = (
            _env_bool("ASK_OPTIONAL_INTEGRATIONS_ENABLED")
            if os.getenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED") is not None
            else bool(getattr(settings, "ASK_OPTIONAL_INTEGRATIONS_ENABLED", False))
        )
        self.timeout_seconds = timeout_seconds or float(setting("TINYFISH_TIMEOUT_SECONDS", "30"))
        self.search_url = str(
            search_url or setting("TINYFISH_SEARCH_URL", "https://api.search.tinyfish.ai")
        ).rstrip("/")
        self.fetch_url = str(
            fetch_url or setting("TINYFISH_FETCH_URL", "https://api.fetch.tinyfish.ai")
        ).rstrip("/")
        self.browser_url = str(
            browser_url or setting("TINYFISH_BROWSER_URL", "https://api.browser.tinyfish.ai")
        ).rstrip("/")
        self.research_url = str(
            research_url or setting("TINYFISH_RESEARCH_URL", "https://agent.tinyfish.ai")
        ).rstrip("/")
        self._mode = str(setting("TINYFISH_MODE", "off")).strip().lower()

    @property
    def configured(self) -> bool:
        return bool(self.enabled and self.optional_integrations_enabled and self.api_key)

    @property
    def mode(self) -> str:
        return os.getenv("TINYFISH_MODE", self._mode).strip().lower()

    def status(self) -> dict[str, Any]:
        if not self.enabled:
            return {"status": "disabled", "configured": False, "mode": self.mode}
        if not self.optional_integrations_enabled:
            return {
                "status": "disabled",
                "configured": False,
                "mode": self.mode,
                "message": "Enable ASK_OPTIONAL_INTEGRATIONS_ENABLED before using cloud web providers.",
            }
        if not self.api_key:
            return {
                "status": "not_configured",
                "configured": False,
                "mode": self.mode,
                "message": "TINYFISH_API_KEY is not configured on the server.",
            }
        return {"status": "configured_unverified", "configured": True, "mode": self.mode,
                "message": "Credentials are configured. No live connection has been tested."}

    def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        if not self.configured:
            raise TinyFishProviderError("TinyFish is not enabled and configured for this workspace.")
        headers = dict(kwargs.pop("headers", {}) or {})
        headers.update({"X-API-Key": self.api_key, "Accept": "application/json"})
        if "json" in kwargs:
            headers["Content-Type"] = "application/json"
        try:
            response = httpx.request(method, url, headers=headers, timeout=self.timeout_seconds, **kwargs)
            enforce_response_byte_cap(len(response.content), DEFAULT_MAX_FETCH_BYTES)
            data = response.json() if response.content else {}
        except (httpx.HTTPError, ValueError, OSError) as exc:
            raise TinyFishProviderError(f"TinyFish request failed ({type(exc).__name__}).") from exc
        if response.status_code >= 400:
            raise TinyFishProviderError(
                f"TinyFish returned HTTP {response.status_code}.",
                status_code=response.status_code,
            )
        if not isinstance(data, dict):
            raise TinyFishProviderError("TinyFish returned a non-object response.")
        return data

    def search(self, request: SearchRequest) -> SearchResponse:
        params: dict[str, Any] = {
            "query": request.query,
            "language": request.language,
            "page": 0,
        }
        if request.country:
            params["location"] = request.country
        if request.allowed_domains:
            params["include_domains"] = ",".join(request.allowed_domains[:20])
        if request.blocked_domains:
            params["exclude_domains"] = ",".join(request.blocked_domains[:20])
        data = self._request("GET", self.search_url, params=params)
        results: list[SearchResultItem] = []
        for raw in data.get("results", []) if isinstance(data.get("results"), list) else []:
            if not isinstance(raw, dict) or not raw.get("url"):
                continue
            url = str(raw["url"])
            try:
                parsed = urlparse(url)
                host = (parsed.hostname or "").lower().rstrip(".")
            except ValueError:
                continue
            if parsed.scheme not in ("http", "https") or not host or parsed.username or parsed.password:
                continue
            def matches_domain(domain: str) -> bool:
                domain = domain.lower().strip().rstrip(".")
                return bool(domain and (host == domain or host.endswith("." + domain)))
            if request.allowed_domains and not any(matches_domain(d) for d in request.allowed_domains):
                continue
            if any(matches_domain(d) for d in request.blocked_domains):
                continue
            domain = str(raw.get("domain") or raw.get("site_name") or (urlparse(url).hostname or "")).lower()
            results.append(
                SearchResultItem(
                    title=str(raw.get("title") or domain or url)[:250],
                    url=url,
                    snippet=str(raw.get("snippet") or "")[:500],
                    source_provider="tinyfish_search",
                    domain=domain,
                    retrieved_at=utc_now(),
                )
            )
            if len(results) >= request.limit:
                break
        return SearchResponse(
            query=request.query,
            provider_used="tinyfish_search",
            results=results,
            degraded=False,
        )

    def fetch(self, request: FetchRequest) -> FetchResponse:
        if request.discovery_only and any(directory_source(url) for url in request.urls):
            raise TinyFishProviderError("Directory extraction requires separate permission.")
        validate_fetch_batch(request.urls, max_batch=10)
        for raw_url in request.urls:
            validate_public_url(raw_url)
        tiny_format = "markdown" if request.format == "text" else request.format
        payload: dict[str, Any] = {
            "urls": request.urls,
            "format": tiny_format,
            "links": request.extract_links,
            "image_links": request.extract_images,
            "page_metadata": request.extract_metadata,
            "ttl": 0 if request.cache_preference == "bypass_cache" else 300,
            "per_url_timeout_ms": max(1000, min(110000, int(self.timeout_seconds * 1000))),
        }
        if request.include_selectors:
            payload["include_selectors"] = request.include_selectors[:20]
        if request.exclude_selectors:
            payload["exclude_selectors"] = request.exclude_selectors[:20]
        data = self._request("POST", self.fetch_url, json=payload)
        results: list[FetchUrlResult] = []
        raw_results = data.get("results", []) if isinstance(data.get("results"), list) else []
        by_url = {
            str(item.get("url")): item for item in raw_results if isinstance(item, dict) and item.get("url")
        }
        raw_errors = data.get("errors", []) if isinstance(data.get("errors"), list) else []
        errors_by_url = {
            str(item.get("url")): item for item in raw_errors if isinstance(item, dict) and item.get("url")
        }
        for url in request.urls:
            raw = by_url.get(url)
            if raw and request.discovery_only and directory_source(str(raw.get("final_url") or url)):
                results.append(FetchUrlResult(url=url, ok=False, format=request.format,
                    error="Redirect to a directory requires separate permission."))
                continue
            if raw is None:
                err = errors_by_url.get(url, {})
                results.append(
                    FetchUrlResult(
                        url=url,
                        ok=False,
                        format=request.format,
                        error=f"TinyFish fetch failed: {err.get('error') or 'no result returned'}",
                        metadata={"provider": "tinyfish_fetch", "request_id": data.get("request_id")},
                    )
                )
                continue
            text = str(raw.get("text") or "")
            fenced = wrap_untrusted_content(
                text, source_label=str(raw.get("final_url") or url), max_chars=12_000
            )
            structured_data = None
            if request.format == "json":
                try:
                    parsed = json.loads(text)
                    structured_data = parsed if isinstance(parsed, dict) else {"data": parsed}
                except ValueError:
                    structured_data = {"raw_text": fenced["wrapped_text"]}
            page_metadata: dict = raw["page_metadata"] if isinstance(raw.get("page_metadata"), dict) else {}
            raw_links: list = raw["links"] if isinstance(raw.get("links"), list) else []
            links = []
            for item in raw_links:
                link = item if isinstance(item, str) else (item.get("url") or item.get("href")) if isinstance(item, dict) else None
                if isinstance(link, str) and link not in links:
                    links.append(link)
            results.append(
                FetchUrlResult(
                    url=url,
                    final_url=str(raw.get("final_url") or url),
                    ok=True,
                    format=request.format,
                    content=fenced["wrapped_text"],
                    structured_data=structured_data,
                    metadata={
                        "provider": "tinyfish_fetch",
                        "title": raw.get("title") or page_metadata.get("title"),
                        "description": raw.get("description"),
                        "language": raw.get("language"),
                        "published_date": raw.get("published_date"),
                        "published_at": raw.get("published_date") or page_metadata.get("published_at"),
                        "canonical_url": raw.get("canonical_url") or page_metadata.get("canonical_url"),
                        "page_metadata": raw.get("page_metadata") if request.extract_metadata else None,
                        "injection_signals": fenced["injection_signals"],
                        "truncated": fenced["truncated"],
                        "request_id": data.get("request_id"),
                    },
                    links=links[:50] if request.extract_links else [],
                    images=list(raw.get("image_links") or []) if request.extract_images else [],
                    retrieved_at=utc_now(),
                )
            )
        return FetchResponse(results=results, rejected_urls=[])

    def create_browser_session(
        self, *, url: str | None = None, timeout_seconds: int | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if url:
            payload["url"] = validate_public_url(url).url
        if timeout_seconds is not None:
            payload["timeout_seconds"] = max(5, min(86400, int(timeout_seconds)))
        return self._request("POST", self.browser_url, json=payload)

    def delete_browser_session(self, session_id: str) -> bool:
        if not session_id.strip():
            raise TinyFishProviderError("TinyFish browser session ID is required.")
        self._request("DELETE", f"{self.browser_url}/{session_id.strip()}")
        return True

    def start_research_async(self, *, query: str, mode: str = "deep") -> dict[str, Any]:
        if mode not in {"deep", "max"}:
            raise TinyFishProviderError("TinyFish research mode must be 'deep' or 'max'.")
        return self._request(
            "POST",
            f"{self.research_url}/v1/automation/run-research-async",
            json={"query": query, "mode": mode},
        )

    def get_research_run(self, research_run_id: str) -> dict[str, Any]:
        if not research_run_id.strip():
            raise TinyFishProviderError("TinyFish research run ID is required.")
        return self._request("GET", f"{self.research_url}/v1/research-run/{research_run_id.strip()}")

    def cancel_research_run(self, research_run_id: str) -> dict[str, Any]:
        if not research_run_id.strip():
            raise TinyFishProviderError("TinyFish research run ID is required.")
        return self._request(
            "POST", f"{self.research_url}/v1/research-run/{research_run_id.strip()}/cancel"
        )
