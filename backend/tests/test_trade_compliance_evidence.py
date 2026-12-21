"""Synthetic compliance evidence tests. No external requests."""
from app.core.config import get_settings
from app.trade_ai.ask.orchestrator import ASKOrchestrator
from app.trade_ai.ask.schemas import (
    ASKMode,
    ASKRunRequest,
    FetchResponse,
    FetchUrlResult,
    SearchResponse,
    SearchResultItem,
)


def test_official_compliance_evidence(monkeypatch):
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    official = "https://apeda.gov.in/synthetic-rice-guidance"
    blog = "https://trade-blog.example/rice"
    queries = []

    class Search:
        def search(self, request):
            queries.append(request)
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic guidance", url=official, source_provider="fixture"),
                SearchResultItem(title="Blog", url=blog, source_provider="fixture")])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content="Synthetic rice export requires Test Certificate A." if url == official else "Rice export duty is 99 percent.",
                metadata={"published_at": "2024-01-01"}) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="What documents are required to export Indian basmati rice to the UAE? Show official sources and dates.",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True))
    assert queries and "apeda.gov.in" in queries[0].allowed_domains
    assert "Test Certificate A" in result.answer_markdown
    assert official in result.answer_markdown and "2024-01-01" in result.answer_markdown
    assert "99 percent" not in result.answer_markdown
    assert "manual confirmation" in result.answer_markdown
