from app.trade_ai.ask.orchestrator import ASKOrchestrator, _public_price_rows
from app.trade_ai.ask.schemas import (
    ASKRunRequest,
    FetchResponse,
    FetchUrlResult,
    SearchResponse,
    SearchResultItem,
)


def test_price_table_requires_matching_product_and_currency():
    page = FetchUrlResult(url="https://example.com/prices", ok=True, metadata={
        "title": "Basmati rice export prices", "price_tables": [[
            ["Variety", "MOQ", "FOB Mundra (USD)"],
            ["1121", "25 MT", "US$ 1,060 / Ton"],
            ["Non-Basmati rice", "10 MT", "US$ 900 / Ton"],
            ["Basmati rice", "10 MT", "Request quote"],
        ]]})
    rows = _public_price_rows(page, "basmati rice")
    assert len(rows) == 1
    assert rows[0]["currency"] == "USD" and rows[0]["unit"] == "Ton" and rows[0]["moq"] == "25 MT"
    page.metadata["price_tables"] = [[["Product", "Price"], ["Basmati rice", "$ 900"]]]
    assert not _public_price_rows(page, "basmati rice")


def test_public_price_research_uses_fetched_evidence_without_paid_calls(monkeypatch):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            assert not request.allow_paid_integrations
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title="Example prices", url="https://example.com/prices", source_provider="synthetic")])

    class Fetch:
        def fetch_batch(self, request):
            assert not request.allow_paid_integrations and request.cache_preference == "bypass_cache"
            return FetchResponse(results=[FetchUrlResult(url=request.urls[0], ok=True, metadata={
                "site_name": "Example", "price_tables": [[["Product", "Price", "MOQ"],
                    ["Basmati rice", "USD 900 per metric tonne", "20 MT"]]]})])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Show latest basmati rice supplier prices in UAE", public_leads_only=True, web_consent=True,
        depth="deep", budget={"max_fetch_urls": 24, "max_time_seconds": 180}))
    assert result.status == "completed"
    assert "USD 900 per metric tonne" in result.answer_markdown
    assert "https://example.com/prices" in result.answer_markdown
    assert len(result.evidences) == 1
    assert result.public_price_rows[0]["unit_price"] == 900
    assert result.public_price_rows[0]["currency"] == "USD"
    assert result.public_price_rows[0]["commodity"] == "basmati rice"


def test_price_ranges_and_conflicting_currencies_are_not_comparable(monkeypatch):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="synthetic", results=[
                SearchResultItem(title="Example", url="https://example.com/prices", source_provider="synthetic")])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=request.urls[0], ok=True, metadata={
                "price_tables": [[["Product", "Price USD"], ["Basmati rice", "USD 900-950 / MT"],
                                  ["Basmati rice", "EUR 800 / MT"]]]})])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Show basmati rice supplier prices", public_leads_only=True, web_consent=True))
    assert len(result.public_price_rows) == 1
    assert result.public_price_rows[0]["unit_price"] is None
