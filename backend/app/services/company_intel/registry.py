"""Provider registry with ordered fallback chains and lightweight circuit breaking."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from .adapters import (
    PUBLIC_API_CATALOG,
    ApedaRegistryAdapter,
    CompaniesHouseProvider,
    GleifProvider,
    McaIndiaProvider,
    OpenCorporatesProvider,
    PublicWebsiteMetaProvider,
    SecEdgarProvider,
    UnComtradeProvider,
    WikidataProvider,
    WorldBankTradeProvider,
)
from .base import BaseIntelProvider, ProviderQueryResult, ProviderStatus

_CIRCUIT_FAIL_THRESHOLD = 3
_CIRCUIT_COOLDOWN_SECONDS = 60.0


class IntelProviderRegistry:
    """Manages registered providers, fallback execution order, and health status."""

    def __init__(self, providers: list[BaseIntelProvider] | None = None) -> None:
        self._providers: list[BaseIntelProvider] = providers or [
            GleifProvider(),
            SecEdgarProvider(),
            WikidataProvider(),
            CompaniesHouseProvider(),
            McaIndiaProvider(),
            OpenCorporatesProvider(),
            ApedaRegistryAdapter(),
            UnComtradeProvider(),
            WorldBankTradeProvider(),
            PublicWebsiteMetaProvider(),
        ]
        self._by_id: dict[str, BaseIntelProvider] = {p.provider_id: p for p in self._providers}
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def get(self, provider_id: str) -> BaseIntelProvider | None:
        return self._by_id.get(provider_id)

    def _is_circuit_open(self, provider_id: str) -> bool:
        with self._lock:
            until = self._open_until.get(provider_id, 0.0)
            if until and time.monotonic() < until:
                return True
            if until:
                self._open_until.pop(provider_id, None)
                self._failures[provider_id] = 0
            return False

    def _record_outcome(self, provider_id: str, ok: bool) -> None:
        with self._lock:
            if ok:
                self._failures[provider_id] = 0
                self._open_until.pop(provider_id, None)
                return
            count = self._failures.get(provider_id, 0) + 1
            self._failures[provider_id] = count
            if count >= _CIRCUIT_FAIL_THRESHOLD:
                self._open_until[provider_id] = time.monotonic() + _CIRCUIT_COOLDOWN_SECONDS

    def list_statuses(self) -> list[ProviderStatus]:
        statuses: list[ProviderStatus] = []
        for p in self._providers:
            st = p.get_status()
            if st.configured and self._is_circuit_open(p.provider_id):
                st = ProviderStatus(
                    provider_id=st.provider_id,
                    name=st.name,
                    status="degraded",
                    configured=st.configured,
                    keyless=st.keyless,
                    license_note=st.license_note,
                    official_docs_url=st.official_docs_url,
                    reason="Circuit breaker temporarily open after repeated failures.",
                    capabilities=st.capabilities,
                    checked_at=st.checked_at,
                )
            statuses.append(st)
        return statuses

    def discover_public_apis(self) -> list[dict[str, Any]]:
        statuses = {s.provider_id: s.to_dict() for s in self.list_statuses()}
        catalog: list[dict[str, Any]] = []
        for item in PUBLIC_API_CATALOG:
            st = statuses.get(item["id"])
            catalog.append(
                {
                    **item,
                    "adapter_present": st is not None,
                    "runtime_status": st["status"] if st else "catalog_only",
                }
            )
        return catalog

    def search_with_fallback(
        self,
        query: str,
        *,
        country: str | None = None,
        limit: int = 10,
        provider_ids: list[str] | None = None,
        client: httpx.Client | None = None,
        max_workers: int = 4,
    ) -> list[ProviderQueryResult]:
        unknown_results: list[ProviderQueryResult] = []
        if provider_ids:
            targets: list[BaseIntelProvider] = []
            for pid in provider_ids:
                p = self._by_id.get(pid)
                if p is None:
                    unknown_results.append(
                        ProviderQueryResult(
                            provider_id=pid,
                            status="unavailable",
                            message=f"Unknown provider_id '{pid}'.",
                        )
                    )
                else:
                    targets.append(p)
        else:
            targets = [p for p in self._providers if p.capabilities.company_search]

        results: list[ProviderQueryResult] = list(unknown_results)
        runnable: list[BaseIntelProvider] = []
        for provider in targets:
            if not provider.capabilities.company_search:
                results.append(
                    ProviderQueryResult(
                        provider.provider_id,
                        "unavailable",
                        message=f"Provider '{provider.provider_id}' does not support company_search.",
                    )
                )
                continue
            if self._is_circuit_open(provider.provider_id):
                results.append(
                    ProviderQueryResult(
                        provider.provider_id,
                        "unavailable",
                        message="Skipped (circuit breaker open).",
                    )
                )
                continue
            runnable.append(provider)

        def _invoke(provider: BaseIntelProvider) -> ProviderQueryResult:
            res = provider.search_companies(query, country=country, limit=limit, client=client)
            if provider.is_configured():
                self._record_outcome(provider.provider_id, res.status != "unavailable")
            return res

        # Run in bounded parallel when no shared httpx.Client is passed;
        # keep sequential when sharing a client (e.g., mock transports in tests).
        if client is None and len(runnable) > 1 and max_workers > 1:
            workers = min(max_workers, len(runnable))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_invoke, p) for p in runnable]
                for fut in futures:
                    results.append(fut.result())
        else:
            for provider in runnable:
                results.append(_invoke(provider))
        return results

    def verify_with_fallback(
        self,
        *,
        name: str | None = None,
        identifier: str | None = None,
        identifier_type: str | None = None,
        country: str | None = None,
        provider_ids: list[str] | None = None,
        client: httpx.Client | None = None,
    ) -> list[ProviderQueryResult]:
        targets = (
            [self._by_id[pid] for pid in provider_ids if pid in self._by_id]
            if provider_ids
            else [p for p in self._providers if p.capabilities.company_verify]
        )
        results: list[ProviderQueryResult] = []
        for provider in targets:
            if not provider.capabilities.company_verify:
                continue
            res = provider.verify_company(
                name=name,
                identifier=identifier,
                identifier_type=identifier_type,
                country=country,
                client=client,
            )
            results.append(res)
            if res.status == "verified" and identifier:
                break
        return results


_default_registry: IntelProviderRegistry | None = None
_registry_lock = threading.Lock()


def get_intel_provider_registry() -> IntelProviderRegistry:
    global _default_registry
    with _registry_lock:
        if _default_registry is None:
            _default_registry = IntelProviderRegistry()
        return _default_registry
