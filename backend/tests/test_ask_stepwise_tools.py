from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import browser_sessions
from app.trade_ai.ask import ASKMode, ASKOrchestrator, ASKRunRequest
from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult


def test_browser_start_failure_is_not_reported_as_active(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(get_settings(), "STAGING_OFFLINE_PROVIDERS", False)
    db = Mock()
    db.query.return_value.filter.return_value.count.return_value = 0
    def add_session(session):
        session.id = uuid4()
    db.add.side_effect = add_session
    monkeypatch.setattr(browser_sessions, "validate_public_url", lambda url: SimpleNamespace(url=url))
    monkeypatch.setattr(browser_sessions, "_session_visit", Mock(side_effect=RuntimeError("offline")))
    with pytest.raises(HTTPException) as error:
        browser_sessions.start_browser_session(
            db, org_id=uuid4(), user_id=uuid4(), start_url="https://example.org/"
        )
    assert error.value.status_code == 503
    assert db.add.call_args.args[0].status == "failed"


def test_browser_respects_public_web_configuration(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", False)
    monkeypatch.setattr(browser_sessions, "validate_public_url", lambda url: SimpleNamespace(url=url))
    with pytest.raises(HTTPException) as error:
        browser_sessions.start_browser_session(
            Mock(), org_id=uuid4(), user_id=uuid4(), start_url="https://example.org/"
        )
    assert error.value.status_code == 503


def test_browser_action_failure_is_not_a_success(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(get_settings(), "STAGING_OFFLINE_PROVIDERS", False)
    db = Mock()
    org_id = uuid4()
    session = SimpleNamespace(id=uuid4(), organization_id=org_id, profile_id=None, status="active", current_url="https://example.org/",
                              start_url="https://example.org/",
                              expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))
    monkeypatch.setattr(browser_sessions, "_session_visit", Mock(side_effect=RuntimeError("offline")))
    with pytest.raises(HTTPException) as error:
        browser_sessions.run_browser_action(db, sess=session, org_id=org_id, user_id=uuid4(), action="extract")
    assert error.value.status_code == 503
    assert session.status == "failed"


def test_explicit_public_fetch_does_not_use_models_or_search(monkeypatch):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    search, fetch, model = Mock(), Mock(), Mock()
    fetch.fetch_batch.return_value = FetchResponse(results=[
        FetchUrlResult(url="https://example.org/", ok=True, format="text", content="Synthetic public page")
    ])
    result = ASKOrchestrator(search_provider=search, fetch_provider=fetch, selected_completion=model).run(
        ASKRunRequest(goal="Fetch https://example.org/", mode=ASKMode.FETCH, public_fetch_only=True,
                      urls=["https://example.org/"], web_consent=True, document_context="private fixture",
                      selected_provider="gemini", selected_model="configured-model")
    )
    assert fetch.fetch_batch.called
    assert result.fetch_results[0].ok
    search.search.assert_not_called()
    model.assert_not_called()
