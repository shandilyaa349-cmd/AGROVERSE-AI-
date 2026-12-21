"""Synthetic public notices. No network or provider calls."""
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.trade_ai.ask.schemas import FetchUrlResult, RequirementFilters
from app.trade_ai.ask.sourcing_sources import (
    current_requirement_status,
    extract_buying_requirements,
    requirement_search,
)

TODAY = date(2026, 12, 23)
CHECKED = datetime(2026, 12, 23, tzinfo=UTC)


def notice(url="https://notices.example/rfq/1", **changes):
    fields = {
        "Buyer": "Synthetic Rice Buyer", "Buyer country": "UAE", "Buyer website": "https://notices.example",
        "Commodity": "Basmati rice", "Specifications": "1121",
        "Required quantity": "25 metric tonnes", "Published date": "2026-12-20",
        "Closing date": "2027-01-10", "RFQ number": "TEST-001", "Status": "Open",
        "Delivery country": "UAE",
    }
    fields.update(changes)
    return FetchUrlResult(url=url, final_url=url, ok=True, retrieved_at=CHECKED,
        metadata={"title": "Request for Quotation — rice", "canonical_url": url},
        content="\n".join(f"{k}: {v}" for k, v in fields.items()))


def extract(pages, **kwargs):
    return extract_buying_requirements(pages, commodity="basmati rice", today=TODAY, **kwargs)


def test_active_expired_and_unknown_are_separate():
    active = extract([notice()])[0]
    assert active["status"] == "active"
    assert active["quantity"] == 25
    assert extract([notice(**{"Closing date": "2026-12-22"})])[0]["status"] == "expired"
    assert extract([notice(**{"Status": "Cancelled"})])[0]["status"] == "unknown"
    assert extract([notice(**{"Closing date": "2026-12-23"})])[0]["status"] == "unknown"
    assert current_requirement_status(active, CHECKED + timedelta(days=2)) == "unknown"
    no_canonical = notice()
    no_canonical.metadata.pop("canonical_url")
    assert extract([no_canonical])[0]["status"] == "active"
    no_canonical.metadata["canonical_url"] = "https://other.example/notice"
    assert extract([no_canonical])[0]["status"] == "unknown"
    repost = notice(**{"Buyer website": "https://buyer.example"})
    assert extract([repost])[0]["status"] == "unknown"


def test_notice_tables_and_definition_lists_preserve_fields():
    page = notice()
    page.content = """| Field | Value |
| --- | --- |
| **Buyer** | Synthetic Rice Buyer |
| Buyer website | [Official site](https://notices.example) |
| Buyer country | UAE |
| Commodity | Basmati rice |
| RFQ number | TEST-001 |
| Status | Open |
| Required quantity | 25 metric tonnes |
Published date
2026-12-20
Closing date:
2027-01-10
"""
    result = extract([page])[0]
    assert result["status"] == "active"
    assert result["quantity"] == 25
    assert result["buyer_country"] == "AE"


def test_duplicate_and_profile_pages_do_not_establish_demand():
    profile = notice("https://company.example/about")
    profile.metadata["title"] = "Rice trading company"
    duplicate = notice("https://notices.example/rfq/2")
    assert len(extract([notice(), notice("https://notices.example/rfq/1?utm_source=test"), duplicate, profile])) == 1
    blocked = notice("https://alibaba.com/product/1")
    assert extract([blocked]) == []


def test_filters_require_evidence_and_keep_country_and_destination_separate():
    filters = RequirementFilters(buyer_country="AE", destination_country="AE", min_quantity_kg=25000,
        published_from=TODAY - timedelta(days=7), published_to=TODAY,
        closing_from=TODAY, closing_to=date(2027, 1, 20))
    assert len(extract([notice()], filters=filters)) == 1
    assert extract([notice(**{"Buyer country": "India"})], filters=filters) == []
    assert extract([notice(**{"Delivery country": "India"})], filters=filters) == []
    assert extract([notice(**{"Required quantity": "unknown"})], filters=filters) == []
    assert extract([notice(**{"Published date": "2026-11-01"})], goal="last 7 days") == []
    assert extract([notice(**{"Published date": "2026-12-16"})], goal="last 7 days") == []
    assert extract([notice(**{"Published date": "2026-12-24"})], goal="last 7 days") == []
    assert len(extract([notice(**{"Published date": "2026-12-17"})], goal="last 7 days")) == 1
    assert extract([notice(**{"Required quantity": ", kg"})])[0]["quantity"] is None
    with pytest.raises(ValidationError):
        RequirementFilters(published_from=date(2027, 1, 1), published_to=TODAY)
    with pytest.raises(ValidationError):
        RequirementFilters(buyer_country="ZZ")


def test_intent_does_not_treat_drafting_as_discovery():
    assert requirement_search("Find recent UAE buying requirements for basmati rice")
    assert requirement_search("Show agricultural RFQs published in the last 7 days")
    assert not requirement_search("Draft an RFQ for basmati rice")


def test_model_can_only_reorder_existing_notices():
    from app.trade_ai.ask.orchestrator import _ordered_requirements

    rows = [{"status": "expired"}, {"status": "active"}, {"status": "unknown"}]
    assert [r["status"] for r in _ordered_requirements(rows, "[0, 2, 1]")] == ["active", "unknown", "expired"]
    for invalid in ('[0, 0, 1]', '[0, 1]', '[true, 1, 2]', '{"order": [0, 1, 2]}', 'invented buyer'):
        with pytest.raises(ValueError):
            _ordered_requirements(rows, invalid)


@pytest.mark.parametrize("provider,consent,expected_calls", [
    ("ollama", False, 1), ("gemini", False, 0), ("gemini", True, 1),
])
def test_selected_model_orders_only_when_authorized(monkeypatch, provider, consent, expected_calls):
    from app.core.config import get_settings
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import (
        ASKMode,
        ASKRunRequest,
        FetchResponse,
        SearchResponse,
        SearchResultItem,
    )

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    pages = [notice(), notice("https://notices.example/rfq/2", **{"RFQ number": "TEST-002"})]
    today = datetime.now(UTC)
    for page in pages:
        page.retrieved_at = today
        page.content = page.content.replace("2026-12-20", (today.date() - timedelta(days=2)).isoformat())
        page.content = page.content.replace("2027-01-10", (today.date() + timedelta(days=20)).isoformat())
    calls = []

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic RFQ", url=p.url, source_provider="fixture") for p in pages])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=pages)

    def complete(prompt, system, tokens, on_delta):
        calls.append(prompt)
        return "[1, 0]", f"{provider}:fixture", 12

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(), selected_completion=complete).run(
        ASKRunRequest(goal="Find buying requirements for basmati rice", commodity="basmati rice",
            mode=ASKMode.RESEARCH, policy_mode="cloud_authorized" if consent else "auto_local_first", web_consent=True,
            selected_provider=provider, selected_model="fixture", cloud_consent=consent,
            cloud_budget_usd=0.01 if consent else 0))
    assert len(calls) == expected_calls
    assert len(result.buying_requirements) == 2
    if expected_calls:
        assert result.buying_requirements[0]["reference"] == "TEST-002"
        assert result.provider_used == f"{provider}:fixture"


def test_ask_uses_fetched_notice_not_company_or_search_snippet(monkeypatch):
    from app.core.config import get_settings
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import (
        ASKMode,
        ASKRunRequest,
        FetchResponse,
        SearchResponse,
        SearchResultItem,
    )

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    page = notice()
    page.retrieved_at = datetime.now(UTC)
    page.content = page.content.replace("2026-12-20", (datetime.now(UTC).date() - timedelta(days=2)).isoformat())
    page.content = page.content.replace("2027-01-10", (datetime.now(UTC).date() + timedelta(days=20)).isoformat())

    class Search:
        def search(self, request):
            assert "RFQ" in request.public_query
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic notice", url=page.url, source_provider="fixture"),
                SearchResultItem(title="Buyer profile", url="https://company.example/about", source_provider="fixture"),
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[page if url == page.url else FetchUrlResult(
                url=url, ok=True, content="We import basmati rice", metadata={"title": "Company profile"}
            ) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find recent UAE buying requirements for basmati rice", commodity="basmati rice",
        country="AE", requirement_filters=RequirementFilters(buyer_country="AE"),
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
    ))
    assert len(result.buying_requirements) == 1
    assert result.buying_requirements[0]["status"] == "active"
    assert not result.discovered_companies
    assert page.url in result.answer_markdown
