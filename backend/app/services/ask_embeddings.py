"""Real embedding generation for ASK documents; no deterministic/mock fallback."""

from __future__ import annotations

import hashlib
import math
import time
from typing import Any

import httpx

from app.core.config import get_settings

_VECTOR_DIMENSIONS = 768


class EmbeddingProviderError(RuntimeError):
    """Configured embedding provider failed or returned invalid vectors."""


def _post_embedding(endpoint: str, *, body: dict, headers: dict, timeout: float, retry_local: bool):
    """Retry only local, read-only embedding requests within the original time budget."""
    deadline = time.monotonic() + timeout
    for attempt in range(2 if retry_local else 1):
        remaining = max(0.01, deadline - time.monotonic())
        try:
            response = httpx.post(endpoint, json=body, headers=headers, timeout=remaining)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            transient = isinstance(exc, (httpx.TimeoutException, httpx.ConnectError)) or (
                isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {429, 502, 503, 504}
            )
            if not retry_local or attempt or not transient or deadline - time.monotonic() <= 0.25:
                raise
            time.sleep(0.25)
    raise AssertionError("Unreachable")


def embedding_fingerprint() -> str | None:
    settings = get_settings()
    provider = settings.ASK_EMBEDDING_PROVIDER.strip().lower()
    if provider not in {"ollama", "openai_compatible"}:
        return None
    identity = f"{provider}\0{settings.ASK_EMBEDDING_BASE_URL.rstrip('/')}\0{settings.ASK_EMBEDDING_MODEL}"
    return hashlib.sha256(identity.encode()).hexdigest()


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Embed text batches using the configured Ollama or OpenAI-compatible endpoint.

    ``None`` means semantic retrieval is intentionally disabled. Provider failures
    raise an explicit error so lexical results never masquerade as hybrid results.
    """
    settings = get_settings()
    provider = settings.ASK_EMBEDDING_PROVIDER.strip().lower()
    if provider in {"", "disabled", "none"}:
        return None
    if provider not in {"ollama", "openai_compatible"}:
        raise EmbeddingProviderError("ASK_EMBEDDING_PROVIDER must be disabled, ollama, or openai_compatible")
    if not texts:
        return []
    base_url = settings.ASK_EMBEDDING_BASE_URL.strip().rstrip("/")
    model = settings.ASK_EMBEDDING_MODEL.strip()
    if not base_url or not model:
        raise EmbeddingProviderError("Embedding provider URL and model must be configured")
    headers: dict[str, str] = {}
    if provider == "openai_compatible":
        if not settings.ASK_ALLOW_PAID_PROVIDERS:
            raise EmbeddingProviderError("External embedding provider is disabled")
        if not settings.ASK_EMBEDDING_API_KEY.strip():
            raise EmbeddingProviderError("ASK_EMBEDDING_API_KEY is required for the configured provider")
        headers["Authorization"] = f"Bearer {settings.ASK_EMBEDDING_API_KEY.strip()}"
        endpoint = f"{base_url}/embeddings"
        body: dict[str, Any] = {"model": model, "input": texts}
    else:
        endpoint = f"{base_url}/api/embed"
        body = {"model": model, "input": texts}
    try:
        response = _post_embedding(endpoint, body=body, headers=headers,
                                   timeout=settings.ASK_EMBEDDING_TIMEOUT_SECONDS, retry_local=provider == "ollama")
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise EmbeddingProviderError(f"Embedding provider request failed ({type(exc).__name__})") from exc
    raw = payload.get("embeddings") if provider == "ollama" else [
        item.get("embedding") for item in sorted(payload.get("data", []), key=lambda item: item.get("index", 0))
    ]
    expected = _VECTOR_DIMENSIONS
    if not isinstance(raw, list) or len(raw) != len(texts):
        raise EmbeddingProviderError("Embedding provider returned a different number of vectors than requested")
    vectors: list[list[float]] = []
    for vector in raw:
        if not isinstance(vector, list) or len(vector) != expected:
            raise EmbeddingProviderError(f"Embedding provider must return vectors with {expected} dimensions")
        try:
            normalized = [float(value) for value in vector]
        except (TypeError, ValueError) as exc:
            raise EmbeddingProviderError("Embedding provider returned non-numeric vector data") from exc
        if not all(math.isfinite(value) for value in normalized):
            raise EmbeddingProviderError("Embedding provider returned non-finite vector data")
        vectors.append(normalized)
    return vectors
