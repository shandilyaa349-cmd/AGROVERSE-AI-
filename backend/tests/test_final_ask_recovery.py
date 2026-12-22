from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.security.ask_guards import AskBudgetExceededError, AskBudgetTracker
from app.services import browser_sessions
from app.trade_ai.ask import ASKMode, ASKOrchestrator, ASKRunRequest, SearchResponse, SearchResultItem


def test_offline_research_never_fetches_public_pages(monkeypatch):
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "true")
    search = Mock()
    search.search.return_value = SearchResponse(query="rice buyers", provider_used="fixture", results=[
        SearchResultItem(title="Synthetic source", url="https://example.org/rice", source_provider="fixture")
    ])
    fetch = Mock()
    browser = Mock()
    result = ASKOrchestrator(search_provider=search, fetch_provider=fetch, browser_enricher=browser).run(
        ASKRunRequest(goal="Find rice buyers in UAE", mode=ASKMode.RESEARCH)
    )
    assert search.search.called
    assert all(not call.args[0].include_public_web for call in search.search.call_args_list)
    fetch.fetch_batch.assert_not_called()
    browser.assert_not_called()
    assert any("Public web retrieval is disabled" in item for item in result.limitations)


def test_research_browser_defers_navigation_until_extraction(monkeypatch):
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(get_settings(), "STAGING_OFFLINE_PROVIDERS", False)
    url = "https://example.org/rice"
    db = Mock()
    db.query.return_value.filter.return_value.count.return_value = 0
    monkeypatch.setattr(browser_sessions, "validate_public_url", lambda value: SimpleNamespace(url=value))
    visit = Mock(return_value=(url, None, None))
    monkeypatch.setattr(browser_sessions, "_session_visit", visit)
    session = browser_sessions.start_browser_session(
        db, org_id=uuid4(), user_id=uuid4(), start_url=url, timeout_minutes=5, navigate_on_start=False
    )
    assert session.status == "active"
    visit.assert_not_called()


def test_research_time_budget_stops_further_work():
    tracker = AskBudgetTracker(max_time_seconds=5)
    tracker.started_at -= 6
    with pytest.raises(AskBudgetExceededError) as exc:
        tracker.check_time()
    assert exc.value.metric == "time_seconds"


def test_expired_research_returns_partial_results(monkeypatch):
    monkeypatch.setattr(AskBudgetTracker, "check_time", Mock(side_effect=AskBudgetExceededError("time_seconds", 6, 5)))
    result = ASKOrchestrator().run(ASKRunRequest(goal="Find rice buyers", mode=ASKMode.RESEARCH))
    assert result.status == "partial"
    assert any("time_seconds" in item for item in result.limitations)
