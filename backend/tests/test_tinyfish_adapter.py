"""Contract tests for the opt-in TinyFish Search/Fetch adapter."""

from __future__ import annotations

import json

import httpx

from app.trade_ai.ask import FetchProvider, FetchRequest, SearchProvider, SearchRequest, TinyFishClient


def test_directory_search_requires_paid_opt_in_and_never_falls_back() -> None:
    from app.trade_ai.ask.schemas import SearchResponse

    calls = []

    class TinyFish:
        configured = True
        mode = "primary"

        def search(self, request):
            calls.append(request)
            return SearchResponse(query=request.query, provider_used="tinyfish_search")

    provider = SearchProvider(tinyfish_client=TinyFish(), tinyfish_mode="primary")
    request = SearchRequest(query="rice company directory", public_query="rice company directory",
                            tinyfish_only=True, allowed_domains=["indiamart.com"])
    denied = provider.search(request)
    assert denied.degraded and not calls
    allowed = provider.search(request.model_copy(update={"allow_paid_integrations": True}))
    assert allowed.provider_used == "tinyfish_search" and len(calls) == 1
    assert calls[0].allowed_domains == ["indiamart.com"]
    provider.tinyfish_mode = "off"
    assert provider.search(request.model_copy(update={"allow_paid_integrations": True})).degraded
    assert len(calls) == 1


def test_tinyfish_search_maps_structured_results(monkeypatch) -> None:
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")

    def fake_request(method: str, url: str, **kwargs):
        assert method == "GET"
        assert url == "https://search.test"
        assert kwargs["headers"]["X-API-Key"] == "secret"

        class Response:
            status_code = 200
            content = b'{"results": []}'

            def json(self):
                return {
                    "query": "basmati buyers",
                    "results": [
                        {
                            "title": "Official buyer directory",
                            "url": "https://buyer.example/directory",
                            "snippet": "Published procurement information",
                            "site_name": "buyer.example",
                        }
                    ],
                }

        return Response()

    monkeypatch.setattr(httpx, "request", fake_request)
    client = TinyFishClient(
        api_key="secret",
        enabled=True,
        search_url="https://search.test",
    )
    result = client.search(SearchRequest(query="basmati buyers", country="AE", limit=5))

    assert result.provider_used == "tinyfish_search"
    assert result.results[0].url == "https://buyer.example/directory"
    assert result.results[0].source_provider == "tinyfish_search"


def test_tinyfish_fetch_maps_successes_and_per_url_errors(monkeypatch) -> None:
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")
    monkeypatch.setattr("app.trade_ai.ask.tinyfish_client.validate_fetch_batch", lambda urls, **kwargs: [])
    monkeypatch.setattr(
        "app.trade_ai.ask.tinyfish_client.validate_public_url", lambda url: type("Target", (), {"url": url})()
    )

    def fake_request(method: str, url: str, **kwargs):
        assert method == "POST"
        assert url == "https://fetch.test"
        assert kwargs["json"]["format"] == "markdown"

        class Response:
            status_code = 200
            content = json.dumps({"results": []}).encode()

            def json(self):
                return {
                    "results": [
                        {
                            "url": "https://buyer.example",
                            "final_url": "https://www.buyer.example",
                            "title": "Buyer contact",
                            "text": "procurement@buyer.example",
                            "links": ["https://www.buyer.example/contact", {"href": "https://www.buyer.example/contact"},
                                      {"url": "https://www.buyer.example/about"}, None],
                        }
                    ],
                    "errors": [{"url": "https://missing.example", "error": "page_not_found"}],
                    "request_id": "req-1",
                }

        return Response()

    monkeypatch.setattr(httpx, "request", fake_request)
    client = TinyFishClient(api_key="secret", enabled=True, fetch_url="https://fetch.test")
    result = client.fetch(
        FetchRequest(
            urls=["https://buyer.example", "https://missing.example"],
            extract_links=True,
        )
    )

    assert result.results[0].ok is True
    assert "procurement@buyer.example" in result.results[0].content
    assert result.results[0].links == ["https://www.buyer.example/contact", "https://www.buyer.example/about"]
    assert result.results[1].ok is False
    assert "page_not_found" in (result.results[1].error or "")


def test_search_and_fetch_remain_local_when_tinyfish_is_not_configured(monkeypatch) -> None:
    monkeypatch.delenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", raising=False)
    monkeypatch.delenv("TINYFISH_API_KEY", raising=False)
    monkeypatch.delenv("TINYFISH_ENABLED", raising=False)

    search = SearchProvider(searxng_base_url="")
    fetch = FetchProvider()

    assert (
        search.search(SearchRequest(query="rice", country="IN", limit=1)).provider_used
        == "curated_source_registry"
    )
    assert fetch.tinyfish.configured is False
