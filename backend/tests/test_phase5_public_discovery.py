"""Synthetic tests for public discovery evidence and provider boundaries."""

from datetime import UTC, datetime

from app.services import public_market_discovery as sidecar
from app.trade_ai.ask.schemas import ContactObservation, FetchResponse, FetchUrlResult, SearchResponse
from app.trade_ai.ask.sourcing_sources import (
    extract_buying_requirements,
    product_evidence,
    trade_lane_evidence,
)


def test_separate_trade_activities_do_not_share_products_or_destinations():
    text = "We import rice from India and export wheat to UAE."
    assert product_evidence(text, "rice", "supplier") is None
    assert trade_lane_evidence(text, "rice", "supplier", "AE") is None
    assert trade_lane_evidence(text, "wheat", "supplier", "AE")
    assert product_evidence("We supply rice to wholesalers and importers.", "rice", "buyer") is None
    wrapped = '<untrusted_external_data source="https://example.com/rice-importer">\nWelcome\n</untrusted_external_data>'
    assert product_evidence(wrapped, "rice", "buyer") is None


def test_notice_requires_issuer_host_and_contacts_from_original_page():
    now = datetime(2026, 12, 22, tzinfo=UTC)
    url = "https://agency.gov/rfq/1"
    page = FetchUrlResult(url=url, ok=True, retrieved_at=now, metadata={"title": "Rice RFQ"}, content=(
        "Buyer: Synthetic Buyer\nCommodity: rice\nRFQ number: TEST-1\nStatus: Open\n"
        "Published date: 2026-12-20\nClosing date: 2027-01-10\nEmail: sales@agency.gov"))

    def contacts(text, source):
        return [ContactObservation(contact_type="email", normalized_value="sales@agency.gov", source_url=source),
                ContactObservation(contact_type="email", normalized_value="invented@agency.gov", source_url=source),
                ContactObservation(contact_type="email", normalized_value="sales@agency.gov",
                                   source_url="https://other.example/")]

    result = extract_buying_requirements([page], commodity="rice", today=now.date(), contact_extractor=contacts)[0]
    assert result["status"] == "unknown"
    assert result["source_identity_basis"] == "unconfirmed"
    assert [c["value"] for c in result["contacts"]] == ["sales@agency.gov"]
    page.content += "\nBuyer website: https://agency.gov"
    assert extract_buying_requirements([page], commodity="rice", today=now.date())[0]["status"] == "active"


def test_preview_never_uses_paid_or_private_search_and_checks_price_attribution(monkeypatch):
    settings = sidecar.get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    urls = list(sidecar.SUPPLIER_PAGES)
    calls = []

    class Fetch:
        def __init__(self, **kwargs):
            assert kwargs["tinyfish_mode"] == "disabled"

        def fetch_batch(self, request):
            calls.append(request)
            assert request.discovery_only and not request.allow_paid_integrations
            if request.urls != urls:
                return FetchResponse()
            return FetchResponse(results=[
                FetchUrlResult(url=url, ok=True, content=sidecar.SUPPLIER_PAGES[url] if i == 0 else "Other company",
                    metadata={"price_tables": [[["Product", "Price USD/MT"], ["Basmati rice", "USD 900"]]]})
                for i, url in enumerate(urls)])

    class Search:
        def __init__(self, **kwargs):
            assert kwargs["tinyfish_mode"] == "disabled"
            self.searxng_base_url = "https://private.example"

        def search(self, request):
            assert self.searxng_base_url == ""
            assert request.include_public_web and not request.allow_paid_integrations
            return SearchResponse(query=request.query, provider_used="synthetic")

    monkeypatch.setattr(sidecar, "FetchProvider", Fetch)
    monkeypatch.setattr(sidecar, "SearchProvider", Search)
    result = sidecar._load_preview()
    assert len(calls) == 2
    assert [s["supplier"] for s in result["suppliers"]] == [sidecar.SUPPLIER_PAGES[urls[0]]]
    assert result["products"][0]["excerpt"]
