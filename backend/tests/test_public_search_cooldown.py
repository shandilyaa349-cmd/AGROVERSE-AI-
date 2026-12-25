import httpx
import pytest

from app.trade_ai.ask.providers import SearchProvider
from app.trade_ai.ask.schemas import SearchRequest


def test_public_search_respects_rate_limit_without_repeating_request(monkeypatch):
    calls = []

    def limited(*args, **kwargs):
        calls.append(args[0])
        return httpx.Response(429, headers={"Retry-After": "45"}, request=httpx.Request("POST", args[0]))

    monkeypatch.setattr(httpx, "post", limited)
    monkeypatch.setattr(SearchProvider, "_public_search_next_at", 0.0)
    monkeypatch.setattr(SearchProvider, "_public_search_blocked_until", 0.0)
    provider = SearchProvider(searxng_base_url="", tinyfish_mode="disabled")
    request = SearchRequest(query="rice buyers", public_query="rice UAE importers", include_public_web=True)
    first, second = provider.search(request), provider.search(request)
    assert first.degraded and first.retry_after_seconds == 45
    assert second.degraded and 0 < second.retry_after_seconds <= 45
    assert len(calls) == 1


def test_public_research_recovers_from_transient_failed_batch(monkeypatch):
    from threading import Lock

    from app.core.config import get_settings
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import (
        ASKRunRequest,
        FetchResponse,
        FetchUrlResult,
        SearchResponse,
        SearchResultItem,
    )

    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(get_settings(), "STAGING_OFFLINE_PROVIDERS", False)
    lock, calls = Lock(), []

    class Search:
        def search(self, request):
            with lock:
                calls.append(request)
                number = len(calls)
            if number <= 4:
                return SearchResponse(query=request.query, provider_used="synthetic", degraded=True,
                                      upstream_errors=["Temporary network failure"])
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title="Example Trading LLC", url="https://example-trading.example/",
                                 source_provider="synthetic")])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                metadata={"title": "Example Trading LLC"},
                content="Example Trading LLC\nWe are based in UAE. We import basmati rice.\nPhone: +971 50 123 4567")
                for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 1 UAE basmati rice buyer", public_leads_only=True, web_consent=True,
        depth="deep", budget={"max_records": 1, "max_fetch_urls": 30, "max_time_seconds": 120}))
    assert len(calls) > 4
    assert len(result.discovered_companies) == 1


def test_product_evidence_preserves_shared_import_and_export_object():
    from app.trade_ai.ask.sourcing_sources import product_evidence

    assert product_evidence("We import and export basmati rice.", "basmati rice", "buyer")
    assert product_evidence("We import rice directly from India. Our varieties include Sella Basmati Rice.",
                            "basmati rice", "buyer")
    assert not product_evidence("We import wheat and export basmati rice.", "basmati rice", "buyer")
    assert not product_evidence("We supply basmati rice to importers.", "basmati rice", "buyer")


def test_seed_identity_requires_matching_fetched_site_and_name():
    from app.trade_ai.ask.orchestrator import _apply_public_seed_identity
    from app.trade_ai.ask.schemas import FetchUrlResult

    url = "https://example.com/rice"
    seeds = [("Example Trading LLC", url)]
    page = FetchUrlResult(url=url, final_url=url, ok=True, content="Example Trading LLC imports rice.",
                          metadata={"title": "Rice products"})
    _apply_public_seed_identity(page, seeds)
    assert page.metadata["company_name"] == "Example Trading LLC"
    redirected = FetchUrlResult(url=url, final_url="https://other.example/rice", ok=True,
                                content="Example Trading LLC imports rice.")
    _apply_public_seed_identity(redirected, seeds)
    assert "company_name" not in redirected.metadata


def test_location_accepts_postal_and_first_person_headquarters():
    from app.trade_ai.ask.sourcing_sources import company_location_excerpt

    assert company_location_excerpt("P.O. Box 115747, Dubai, United Arab Emirates.", "AE", "Umai Star")
    assert company_location_excerpt("Headquartered in Dubai, our network spans the region.", "AE", "FNBS")
    assert not company_location_excerpt("We export rice to Dubai and other markets.", "AE", "Example")


@pytest.mark.parametrize("ordering,used_native", [("[1, 0]", True), ("[0, 0]", False)])
def test_public_results_use_local_model_only_for_validated_ordering(monkeypatch, ordering, used_native):
    from app.trade_ai.ask import native_runtime
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import (
        ASKRunRequest,
        FetchResponse,
        FetchUrlResult,
        SearchResponse,
        SearchResultItem,
    )

    calls = []
    monkeypatch.setattr(native_runtime, "enabled", lambda: True)

    def order(model, messages, **kwargs):
        calls.append((model, messages))
        return ordering, 10

    monkeypatch.setattr(native_runtime.runtime, "generate", order)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title=f"Example {name} Trading LLC", url=f"https://{name}.example/",
                                 source_provider="synthetic") for name in ("alpha", "beta")])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                metadata={"title": f"Example {url.split('/')[2].split('.')[0]} Trading LLC"},
                content=f"Example {url.split('/')[2].split('.')[0]} Trading LLC\n"
                        "We are based in UAE. We import basmati rice.\nPhone: +971 50 123 4567")
                for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 2 UAE basmati rice buyers", public_leads_only=True, web_consent=True,
        depth="deep", budget={"max_records": 2, "max_fetch_urls": 30}))
    assert len(result.discovered_companies) == 2
    assert len(calls) == 1
    assert result.provider_used.startswith("agroverse_native:") == used_native
    assert all(c.contacts for c in result.discovered_companies)
