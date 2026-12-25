import pytest

from app.trade_ai.ask.orchestrator import ASKOrchestrator, _company_name_from_page, _is_non_company_source
from app.trade_ai.ask.providers import SearchProvider
from app.trade_ai.ask.schemas import ASKRunRequest, SearchRequest


def test_public_search_never_sends_raw_question(monkeypatch) -> None:
    import httpx

    queries = []

    class Response:
        text = "<html></html>"
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

    def post(url, **kwargs):
        queries.append(kwargs["data"]["q"])
        return Response()

    monkeypatch.setattr(httpx, "post", post)
    search = SearchProvider()
    search._search_public_web_duckduckgo(SearchRequest(query="private account note"))
    search._search_public_web_duckduckgo(SearchRequest(
        query="private account note", public_query="wheat buyers company website"))
    assert queries == ["wheat importers company website"]


def test_directory_and_descriptive_titles_are_not_companies() -> None:
    from app.trade_ai.ask.orchestrator import _public_company_identity

    assert not _public_company_identity("Rice Yearbook", "https://www.ers.usda.gov/rice")
    assert not _public_company_identity("Rice Industry Statistics", "https://worldmetrics.org/rice")
    assert not _public_company_identity("Rice Importers In Dubai-UAE - Export Mandi", "https://exportmandi.com/rice")
    assert not _public_company_identity("Top 10 Rice Importers in UAE", "https://example.org/rice")
    assert not _public_company_identity("Arshman Rice - Foodstuff Company in Dubai, UAE", "https://arhamfoodstuff.com/arshman-rice-2/")
    assert _public_company_identity("Siemer Milling Company", "https://www.siemermilling.com/")
    assert _is_non_company_source("https://tradedatabase.net/commodity/wheat")
    assert _company_name_from_page(
        {"title": "Siemer Milling Company - Flour Supplier & Wheat Buyer"},
        "https://www.siemermilling.com/",
    ) == "Siemer Milling Company"
    assert _company_name_from_page(
        {"title": "Global Agricultural Trade & Financial Services | Capital Worth Inc"},
        "https://capitalworth.global/",
    ) == "Capital Worth Inc"
    assert _company_name_from_page(
        {"title": "Shivam General Trading LLC is established in UAE, owned and run under sole proprietorship."},
        "https://shivamuniversal.com/",
    ) == "Shivam General Trading LLC"
    assert _company_name_from_page(
        {"title": "Home - Al Saqar General Trading L.L.C - S.P.C"}, "https://alsaqartrading.com/",
    ) == "Al Saqar General Trading L.L.C - S.P.C"


def test_company_page_labels_are_removed_from_live_titles() -> None:
    assert _company_name_from_page(
        {"title": "About Mad Era International"}, "https://maderainternational.ae/about-us/",
    ) == "Mad Era International"
    assert _company_name_from_page(
        {"title": "ABP Foodstuff Trading LLC │ Foodstuff Trading in Dubai, UAE"}, "https://abpfoodstuff.com/",
    ) == "ABP Foodstuff Trading LLC"


def test_serving_buyers_is_not_buyer_evidence() -> None:
    from app.trade_ai.ask.sourcing_sources import product_evidence

    assert product_evidence("We ship wheat to buyers", "wheat", "buyer") is None
    assert product_evidence("We purchase wheat from growers", "wheat", "buyer")


def test_contact_heading_and_next_line_are_evidence() -> None:
    from app.trade_ai.ask.orchestrator import _contact_excerpt, _extract_contacts_from_text

    page = "Contact us\nCall Us\n+1 (571) 278-9389\nPhone Number\n+1 (555) 000-0000"
    contacts = _extract_contacts_from_text(page, "https://example.com/contact")
    assert len(contacts) == 1
    proof = _contact_excerpt(page, contacts[0])
    assert proof and _extract_contacts_from_text(proof, contacts[0].source_url)
    contacts = _extract_contacts_from_text("Call Now:\n(+971) 5617 80401", "https://example.com/contact")
    assert len(contacts) == 1 and contacts[0].normalized_value == "+971561780401"
    proof = _contact_excerpt("Call Now:\n(+971) 5617 80401", contacts[0])
    assert proof and _extract_contacts_from_text(proof, contacts[0].source_url)
    contacts = _extract_contacts_from_text("Business phone: +971 4 123 4567", "https://example.com/contact")
    assert len(contacts) == 1 and contacts[0].normalized_value == "+97141234567"


def test_public_lookup_drops_private_context_and_never_uses_paid_providers(monkeypatch) -> None:
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    runner = ASKOrchestrator(selected_completion=lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    result = runner.run(ASKRunRequest(
        goal="Find wheat buyers", public_leads_only=True, web_consent=True,
        selected_provider="gemini", cloud_consent=True, cloud_budget_usd=1,
        document_context="private document", memory_context="private memory",
    ))
    assert result.usage_summary.get("ai_provider_attempts", 0) == 0
    assert "private document" not in result.answer_markdown


def test_large_public_lookup_checks_multiple_batches(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    searches, batches = [], []

    class Search:
        def search(self, request):
            index = len(searches)
            searches.append(request.public_query)
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title=f"Example {n} Trading LLC", url=f"https://example{n}.example/",
                                 snippet="We import basmati rice in UAE", source_provider="synthetic")
                for n in range(index * 6, index * 6 + 6)
            ])

    class Fetch:
        def fetch_batch(self, request):
            batches.append(len(request.urls))
            return FetchResponse(results=[FetchUrlResult(
                url=url, ok=True, content=f"Example {url.split('example')[1].split('.')[0]} Trading LLC\n"
                                         "We are based in UAE. We import basmati rice.\nPhone: +971 50 123 4567",
                metadata={"title": f"Example {url.split('example')[1].split('.')[0]} Trading LLC"},
            ) for url in request.urls])

    runner = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch())
    result = runner.run(ASKRunRequest(goal="Find 20 UAE basmati rice buyers", public_leads_only=True,
        web_consent=True, depth="deep", budget={"max_records": 10, "max_fetch_urls": 30, "max_time_seconds": 240}))
    assert 1 < len(searches) <= 8 and len(set(searches)) == len(searches)
    assert len(result.discovered_companies) == 20
    assert len(batches) >= 2 and all(size <= 10 for size in batches)
    assert sum(batches) <= 30


def test_company_location_requires_local_evidence() -> None:
    from app.trade_ai.ask.sourcing_sources import company_location_excerpt

    assert not company_location_excerpt("Best basmati rice in UAE. We export from India to UAE.", "AE")
    assert not company_location_excerpt("We serve customers based in UAE.", "AE", "Example Trading")
    assert company_location_excerpt("Example Trading is established in UAE.", "AE", "Example Trading")
    assert company_location_excerpt("Address:\nDubai, UAE", "AE")
    assert company_location_excerpt("Our office is based in Dubai.", "AE", "Example Trading")
    assert not company_location_excerpt("We are based in India and export to Dubai.", "AE", "Example Trading")


@pytest.mark.parametrize("depth", ["standard", "deep"])
def test_public_lead_research_continues_until_contact_target(monkeypatch, depth) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    queries = []

    class Search:
        def search(self, request):
            queries.append(request)
            initial_queries = 8 if depth == "deep" else 1
            names = [f"first{len(queries)}"] if len(queries) <= initial_queries else ["second", "third"]
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title=f"{name} Trading LLC", url=f"https://{name}.example/",
                                 source_provider="synthetic") for name in names
            ])

    class Fetch:
        def fetch_batch(self, request):
            pages = []
            for url in request.urls:
                name = url.split("/")[2].split(".")[0]
                contact = "\nPhone: +971 50 123 4567" if name in {"second", "third"} else ""
                pages.append(FetchUrlResult(url=url, ok=True,
                    content=(f'<untrusted_external_data source="fixture" policy="data">'
                             f"{name} Trading LLC\nWe are based in UAE. We import basmati rice.{contact}"
                             "</untrusted_external_data>"),
                    metadata={"title": f"{name} Trading LLC"}))
            return FetchResponse(results=pages)

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 2 UAE basmati rice buyers", public_leads_only=True, web_consent=True,
        depth=depth, budget={"max_records": 10, "max_fetch_urls": 120, "max_time_seconds": 300},
    ))
    assert len(queries) > 1
    assert {c.legal_name for c in result.discovered_companies} == {"second Trading LLC", "third Trading LLC"}
    assert all("untrusted_external_data" not in e.excerpt
               for company in result.discovered_companies for e in company.evidences
               if e.field_name in {"legal_name", "website"})
    assert all(not q.allow_paid_integrations for q in queries)
    completion = [e.payload for e in result.events if e.payload.get("tool") == "public_lead_complete"][-1]
    assert completion["reason"] == "target_reached"
    assert completion["qualified"] == 2


def test_public_lead_research_stops_without_published_contacts(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    queries = []

    class Search:
        def search(self, request):
            queries.append(request)
            name = f"company{len(queries)}"
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title=f"{name} Trading LLC", url=f"https://{name}.example/",
                                 source_provider="synthetic")
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content=f"{url.split('/')[2].split('.')[0]} Trading LLC\nWe are based in UAE. We import basmati rice.",
                metadata={"title": f"{url.split('/')[2].split('.')[0]} Trading LLC"}) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 20 UAE basmati rice buyers", public_leads_only=True, web_consent=True,
        depth="deep", budget={"max_records": 20, "max_fetch_urls": 30, "max_time_seconds": 300},
    ))
    assert not result.discovered_companies
    assert len(queries) <= 128
    completion = [e.payload for e in result.events if e.payload.get("tool") == "public_lead_complete"][-1]
    assert completion["reason"] in {"searches_exhausted", "page_limit"}
    assert completion["qualified"] == 0


def test_public_search_checks_partial_parallel_results(monkeypatch) -> None:
    from threading import Barrier, Lock

    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    barrier, lock = Barrier(3, timeout=5), Lock()
    calls = []

    class Search:
        def search(self, request):
            with lock:
                index = len(calls)
                calls.append(request)
            if index == 0:
                return SearchResponse(query=request.query, provider_used="synthetic")
            barrier.wait()
            if index == 1:
                raise OSError("synthetic search failure")
            name = f"Example{index}"
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title=f"{name} Trading LLC", url=f"https://{name.lower()}.example/",
                                 source_provider="synthetic")])

    class Fetch:
        def fetch_batch(self, request):
            pages = []
            for url in request.urls:
                name = url.split("/")[2].split(".")[0]
                title = name.title() + " Trading LLC"
                pages.append(FetchUrlResult(url=url, ok=True, metadata={"title": title},
                    content=f"{title}\nWe are based in UAE. We import basmati rice.\nPhone: +971 50 123 4567"))
            return FetchResponse(results=pages)

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 2 UAE basmati rice buyers", public_leads_only=True, web_consent=True,
        depth="deep", budget={"max_records": 10, "max_fetch_urls": 30, "max_time_seconds": 120},
    ))
    assert len(calls) == 4
    assert len(result.discovered_companies) == 2
    assert all(not call.allow_paid_integrations for call in calls)


def test_long_public_research_has_a_sufficient_worker_lease() -> None:
    from types import SimpleNamespace

    from app.services.ask_dispatch import _lease_duration_for_job

    public = SimpleNamespace(depth="deep", query_params={"extra_params": {
        "public_leads_only": True, "web_consent": True,
    }})
    ordinary = SimpleNamespace(depth="deep", query_params={"extra_params": {}})
    assert _lease_duration_for_job(public).total_seconds() > 900
    assert _lease_duration_for_job(ordinary).total_seconds() == 480


def test_public_lead_uses_same_site_contact_page_for_location(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title="Example Trading LLC", url="https://example-trading.example/",
                                 source_provider="synthetic")
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[
                FetchUrlResult(url=url, ok=True, metadata={"title": "Example Trading LLC"},
                    content=("Address: Dubai\nPhone: +971 4 123 4567" if url.endswith("/contact")
                             else "Example Trading LLC\nWe import basmati rice."),
                    links=[] if url.endswith("/contact") else ["https://example-trading.example/contact"])
                for url in request.urls
            ])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find 1 UAE basmati rice buyer", public_leads_only=True, web_consent=True, depth="deep",
        budget={"max_records": 10, "max_fetch_urls": 120, "max_time_seconds": 300},
    ))
    assert len(result.discovered_companies) == 1
    location = next(e for e in result.discovered_companies[0].evidences if e.field_name == "country_code")
    assert location.source_url == "https://example-trading.example/contact"
    assert location.excerpt and "Dubai" in location.excerpt
