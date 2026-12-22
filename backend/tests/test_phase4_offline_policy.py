import uuid

import httpx
import pytest

from app.services.ai_providers import ProviderError, resolve_selection
from app.trade_ai.ai_adapter import AIProviderUnavailableError, OllamaAIAdapter
from app.trade_ai.ask.native_runtime import startup_timeout_seconds


def test_disabled_ollama_cannot_be_called_even_directly(monkeypatch):
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")

    def unexpected_request(*args, **kwargs):
        pytest.fail("Disabled Ollama must not receive a network request")

    monkeypatch.setattr(httpx, "get", unexpected_request)
    monkeypatch.setattr(httpx, "post", unexpected_request)
    adapter = OllamaAIAdapter()
    assert not adapter.is_available()
    with pytest.raises(AIProviderUnavailableError, match="disabled"):
        adapter.complete("synthetic question")


def test_disabled_ollama_selection_rejected_before_database_access(monkeypatch):
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "true")
    with pytest.raises(ProviderError, match="provider_disabled"):
        resolve_selection(None, uuid.uuid4(), "ollama", "local-model", False)


@pytest.mark.parametrize(("configured", "expected"), [("5", 30), ("900", 600), ("bad", 120), ("300", 300)])
def test_native_startup_timeout_is_bounded(monkeypatch, configured, expected):
    monkeypatch.setenv("AGROVERSE_NATIVE_STARTUP_TIMEOUT_SECONDS", configured)
    assert startup_timeout_seconds() == expected
