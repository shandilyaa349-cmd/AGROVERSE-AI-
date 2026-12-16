from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models.ask import AskDocumentChunk, Vector
from app.services import ask_embeddings
from app.services.ask_embeddings import EmbeddingProviderError


def test_ollama_embedding_response_is_real_numeric_vector(monkeypatch):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama",
        ASK_EMBEDDING_BASE_URL="http://127.0.0.1:11434",
        ASK_EMBEDDING_MODEL="nomic-embed-text",
        ASK_EMBEDDING_API_KEY="",
        ASK_EMBEDDING_TIMEOUT_SECONDS=20,
    ))
    monkeypatch.setattr(ask_embeddings.httpx, "post", lambda *args, **kwargs: SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {"embeddings": [[0.1] * 768]},
    ))

    assert ask_embeddings.embed_texts(["buyer rice importing"])[0] == [0.1] * 768


def test_configured_embedding_failure_is_not_silently_replaced(monkeypatch):
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="ollama",
        ASK_EMBEDDING_BASE_URL="http://127.0.0.1:11434",
        ASK_EMBEDDING_MODEL="nomic-embed-text",
        ASK_EMBEDDING_API_KEY="",
        ASK_EMBEDDING_TIMEOUT_SECONDS=20,
    ))
    def fail(*_args, **_kwargs):
        raise ask_embeddings.httpx.ConnectError("offline")
    monkeypatch.setattr(ask_embeddings.httpx, "post", fail)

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
