"""Real embedding generation for ASK documents; no deterministic/mock fallback."""

from __future__ import annotations

import hashlib
import math
import os
import time
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.config import get_settings

_VECTOR_DIMENSIONS = 768


class EmbeddingProviderError(RuntimeError):
    """Configured embedding provider failed or returned invalid vectors."""


def private_embeddings_allowed() -> bool:
    """Private ASK documents may only use an explicitly local embedding runtime."""
    settings = get_settings()
    provider = settings.ASK_EMBEDDING_PROVIDER.strip().lower()
    if provider in {"", "disabled", "none", "native"}:
        return True
    if provider != "ollama":
        return False
    try:
        url = urlsplit(settings.ASK_EMBEDDING_BASE_URL)
        return (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
                and url.username is None and url.password is None and not url.query and not url.fragment
                and ":cloud" not in settings.ASK_EMBEDDING_MODEL.lower()
                and "-cloud" not in settings.ASK_EMBEDDING_MODEL.lower())
    except ValueError:
        return False


def _check_ollama_enabled(provider: str) -> None:
    if provider == "ollama" and os.getenv("AGROVERSE_DISABLE_OLLAMA", "").strip().lower() in {"1", "true", "yes"}:
        raise EmbeddingProviderError("Ollama embeddings are disabled via AGROVERSE_DISABLE_OLLAMA")


def _ollama_endpoint(base_url: str, model: str) -> str:
    """Keep loopback requests direct and reject cloud-backed Ollama model tags."""
    if ":cloud" in model.lower() or "-cloud" in model.lower():
        raise EmbeddingProviderError("Cloud Ollama embedding models are disabled")
    try:
        url = urlsplit(base_url)
        port = url.port
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.fragment):
            raise ValueError("invalid URL")
        if url.hostname == "localhost":
            # Avoid DNS resolution for the hostname trusted by the private-document policy.
            url = url._replace(netloc="127.0.0.1" + (f":{port}" if port is not None else ""))
        return urlunsplit(url).rstrip("/") + "/api/embed"
    except ValueError as exc:
        raise EmbeddingProviderError("Invalid Ollama embedding URL") from exc


def _post_embedding(endpoint: str, *, body: dict, headers: dict, timeout: float, retry_local: bool):
    """Retry only local, read-only embedding requests within the original time budget."""
    deadline = time.monotonic() + timeout
    for attempt in range(2 if retry_local else 1):
        remaining = max(0.01, deadline - time.monotonic())
        try:
            if retry_local:
                # Environment proxies can otherwise receive private loopback traffic.
                with httpx.Client(trust_env=False, follow_redirects=False) as client:
                    response = client.post(endpoint, json=body, headers=headers, timeout=remaining)
            else:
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
    _check_ollama_enabled(provider)
    if provider == "native":
        from app.trade_ai.ask.native_embeddings import configured_embeddings
        return configured_embeddings().fingerprint
    if provider not in {"ollama", "openai_compatible"}:
        return None
    identity = f"{provider}\0{settings.ASK_EMBEDDING_BASE_URL.rstrip('/')}\0{settings.ASK_EMBEDDING_MODEL}"
    return hashlib.sha256(identity.encode()).hexdigest()


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Embed text batches using the configured local or OpenAI-compatible provider.

    ``None`` means semantic retrieval is intentionally disabled. Provider failures
    raise an explicit error so lexical results never masquerade as hybrid results.
    """
    settings = get_settings()
    provider = settings.ASK_EMBEDDING_PROVIDER.strip().lower()
    _check_ollama_enabled(provider)
    if provider in {"", "disabled", "none"}:
        return None
    if provider == "native":
        from app.trade_ai.ask.native_embeddings import configured_embeddings
        return configured_embeddings().embed_texts(texts) if texts else []
    if provider not in {"ollama", "openai_compatible"}:
        raise EmbeddingProviderError("ASK_EMBEDDING_PROVIDER must be disabled, native, ollama, or openai_compatible")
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
        endpoint = _ollama_endpoint(base_url, model)
        body = {"model": model, "input": texts}
    try:
        response = _post_embedding(endpoint, body=body, headers=headers,
                                   timeout=settings.ASK_EMBEDDING_TIMEOUT_SECONDS, retry_local=provider == "ollama")
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise EmbeddingProviderError(f"Embedding provider request failed ({type(exc).__name__})") from exc
    try:
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        if provider == "ollama":
            raw = payload.get("embeddings")
        else:
            data = payload["data"]
            if not isinstance(data, list) or len(data) != len(texts):
                raise ValueError("invalid data")
            indexed = {}
            for item in data:
                index = item["index"]
                if type(index) is not int or not 0 <= index < len(texts) or index in indexed:
                    raise ValueError("invalid index")
                indexed[index] = item["embedding"]
            raw = [indexed[index] for index in range(len(texts))]
    except (KeyError, TypeError, ValueError) as exc:
        raise EmbeddingProviderError("Embedding provider returned an invalid response") from exc
    expected = _VECTOR_DIMENSIONS
    if not isinstance(raw, list) or len(raw) != len(texts):
        raise EmbeddingProviderError("Embedding provider returned a different number of vectors than requested")
    vectors: list[list[float]] = []
    for vector in raw:
        if not isinstance(vector, list) or len(vector) != expected:
            raise EmbeddingProviderError(f"Embedding provider must return vectors with {expected} dimensions")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in vector):
            raise EmbeddingProviderError("Embedding provider returned non-numeric vector data")
        try:
            normalized = [float(value) for value in vector]
        except (TypeError, ValueError, OverflowError) as exc:
            raise EmbeddingProviderError("Embedding provider returned non-numeric vector data") from exc
        if not all(math.isfinite(value) for value in normalized) or not any(normalized):
            raise EmbeddingProviderError("Embedding provider returned non-finite or zero vector data")
        vectors.append(normalized)
    return vectors
