"""Synthetic, offline regression cases for ASK routing policy."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.services import ai_routing as routing


def test_ask_review_private_cloud_denied_even_with_destination_consent_synthetic(monkeypatch):
    cfg = routing.RoutingConfig(daily_budget_usd=10, monthly_budget_usd=20)
    monkeypatch.setattr(routing, "config_for", lambda *args: cfg)
    monkeypatch.setattr(routing, "available", lambda *args: ["groq|synthetic"])
    monkeypatch.setattr(routing, "get_settings", lambda: SimpleNamespace(
        ASK_ALLOW_PAID_PROVIDERS=True, ASK_CLOUD_MAX_USD_PER_1K_TOKENS=1,
        ASK_MAX_ESTIMATED_COST_USD=1))
    request = routing.RoutingRequest(data_class="private", destinations=[
        routing.Destination(model="groq|synthetic", budget_usd=0.1)])
    primary, fallbacks, _, _ = routing.plan_route(
        MagicMock(), uuid4(), request, "text", "cloud_authorized", "groq|synthetic")
    assert primary is None and fallbacks == []


@pytest.mark.parametrize("error", ["timeout", "network_error", "incomplete_stream", "invalid_response"])
def test_ask_review_cloud_failure_never_dispatches_another_model_synthetic(error):
    calls = []

    def execute(key, delta):
        calls.append(key)
        if key == "ollama|synthetic-local":
            raise routing.ProviderError("timeout")
        if key == "groq|synthetic-first":
            raise routing.ProviderError(error)
        return "synthetic answer"

    with pytest.raises(routing.ProviderError, match=error):
        routing.run_with_recovery(
            "ollama|synthetic-local", ["groq|synthetic-first", "openai|synthetic-second"],
            routing.RoutingConfig(retry_limit=0), execute,
        )
    assert calls == ["ollama|synthetic-local", "groq|synthetic-first"]


@pytest.mark.parametrize("field", ["fallbacks", "custom_order"])
def test_ask_review_empty_model_entries_rejected_synthetic(field):
    with pytest.raises(ValidationError):
        routing.RoutingConfig(**{field: [""]})
    assert routing.RoutingConfig(default_model="").default_model == ""


@pytest.mark.parametrize("estimated,budget", [(-1, 1), (float("nan"), 1), (float("inf"), 1),
                                              (0.01, float("nan")), (0.01, 0), (None, 1)])
def test_ask_review_invalid_cloud_reservation_rejected_synthetic(monkeypatch, estimated, budget):
    db = MagicMock()
    db.query.return_value.filter.return_value.count.return_value = 0
    db.query.return_value.filter.return_value.filter.return_value.count.return_value = 0
    db.get.return_value.daily_limit = 100
    monkeypatch.setattr(routing, "db_session_with_rls", lambda **kwargs: nullcontext(db))
    monkeypatch.setattr(routing, "config_for", lambda *args: routing.RoutingConfig())
    with pytest.raises(routing.ProviderError, match="cost_limit"):
        routing.reserve_budget(uuid4(), "groq", "synthetic", "chat", estimated, budget)
    db.add.assert_not_called()
