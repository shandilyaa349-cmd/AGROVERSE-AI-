from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models.ask import AskDocumentChunk, Vector
from app.services import ask_embeddings
from app.services.ask_embeddings import EmbeddingProviderError


@pytest.fixture
def mock_ollama_enabled(monkeypatch):
    """Exercise mocked Ollama behavior independently of the process runtime mode."""
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)


def test_ollama_embedding_response_is_real_numeric_vector(monkeypatch, mock_ollama_enabled):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama",
        ASK_EMBEDDING_BASE_URL="http://127.0.0.1:11434",
        ASK_EMBEDDING_MODEL="nomic-embed-text",
        ASK_EMBEDDING_API_KEY="",
        ASK_EMBEDDING_TIMEOUT_SECONDS=20,
    ))
    monkeypatch.setattr(ask_embeddings, "_post_embedding", lambda *args, **kwargs: SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {"embeddings": [[0.1] * 768]},
    ))

    assert ask_embeddings.embed_texts(["buyer rice importing"])[0] == [0.1] * 768


def test_configured_embedding_failure_is_not_silently_replaced(monkeypatch, mock_ollama_enabled):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama",
        ASK_EMBEDDING_BASE_URL="http://127.0.0.1:11434",
        ASK_EMBEDDING_MODEL="nomic-embed-text",
        ASK_EMBEDDING_API_KEY="",
        ASK_EMBEDDING_TIMEOUT_SECONDS=20,
    ))
    def fail(*_args, **_kwargs):
        raise ask_embeddings.httpx.ConnectError("offline")
    monkeypatch.setattr(ask_embeddings, "_post_embedding", fail)

    with pytest.raises(EmbeddingProviderError, match="request failed"):
        ask_embeddings.embed_texts(["buyer rice importing"])


def test_pgvector_type_round_trips_vector_values():
    vector_type = AskDocumentChunk.__table__.c.embedding.type
    assert isinstance(vector_type, Vector)
    bind = vector_type.bind_processor(None)
    result = vector_type.result_processor(None, None)
    encoded = bind([0.25] * 768)
    assert encoded.startswith("[") and encoded.endswith("]")
    assert result(encoded) == [0.25] * 768


def test_external_embeddings_require_explicit_authorization(monkeypatch):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="openai_compatible", ASK_EMBEDDING_BASE_URL="https://example.invalid/v1",
        ASK_EMBEDDING_MODEL="test", ASK_ALLOW_PAID_PROVIDERS=False,
    ))
    monkeypatch.setattr(ask_embeddings.httpx, "post", lambda *a, **kw: pytest.fail("Unexpected network request"))
    with pytest.raises(EmbeddingProviderError, match="disabled"):
        ask_embeddings.embed_texts(["synthetic"])


@pytest.mark.parametrize("payload", [
    [],
    {"data": [{"index": 0, "embedding": [1.0] * 768}] * 2},
    {"data": [{"index": 0, "embedding": [0.0] * 768},
              {"index": 1, "embedding": [1.0] * 768}]},
    {"data": [{"index": 0, "embedding": [True] * 768},
              {"index": 1, "embedding": [1.0] * 768}]},
])
def test_invalid_external_batches_fail_closed(monkeypatch, payload):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="openai_compatible", ASK_EMBEDDING_BASE_URL="https://example.invalid/v1",
        ASK_EMBEDDING_MODEL="synthetic", ASK_ALLOW_PAID_PROVIDERS=True,
        ASK_EMBEDDING_API_KEY="synthetic", ASK_EMBEDDING_TIMEOUT_SECONDS=2,
    ))
    monkeypatch.setattr(ask_embeddings, "_post_embedding",
                        lambda *a, **kw: SimpleNamespace(json=lambda: payload))
    with pytest.raises(EmbeddingProviderError):
        ask_embeddings.embed_texts(["synthetic one", "synthetic two"])


def test_ollama_loopback_is_direct_and_redirects_are_rejected(monkeypatch, mock_ollama_enabled):
    client_type = ask_embeddings.httpx.Client
    requests = []

    def handler(request):
        requests.append(str(request.url))
        return ask_embeddings.httpx.Response(302, headers={"location": "https://example.invalid/embed"})

    def client(**kwargs):
        assert kwargs == {"trust_env": False, "follow_redirects": False}
        return client_type(transport=ask_embeddings.httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(ask_embeddings.httpx, "Client", client)
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama", ASK_EMBEDDING_BASE_URL="http://localhost:11434",
        ASK_EMBEDDING_MODEL="synthetic", ASK_EMBEDDING_TIMEOUT_SECONDS=2,
    ))
    with pytest.raises(EmbeddingProviderError, match="request failed"):
        ask_embeddings.embed_texts(["synthetic"])
    assert requests == ["http://127.0.0.1:11434/api/embed"]


@pytest.mark.parametrize("url,model", [
    ("http://localhost:11434", "synthetic:cloud"),
    ("http://user@localhost:11434", "synthetic"),
    ("http://localhost:11434?target=external", "synthetic"),
])
def test_unsafe_ollama_configuration_never_requests(monkeypatch, url, model):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama", ASK_EMBEDDING_BASE_URL=url,
        ASK_EMBEDDING_MODEL=model, ASK_EMBEDDING_TIMEOUT_SECONDS=2,
    ))
    monkeypatch.setattr(ask_embeddings, "_post_embedding", lambda *a, **kw: pytest.fail("Unexpected request"))
    with pytest.raises(EmbeddingProviderError):
        ask_embeddings.embed_texts(["synthetic"])
