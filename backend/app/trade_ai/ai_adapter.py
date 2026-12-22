"""Optional AI adapters (local Ollama, OpenAI-compatible, deterministic local fallback).

Core marketplace workflows never require paid API keys or a running LLM.
When Ollama or an OpenAI-compatible endpoint is configured and reachable, optional
enrichment/summarization/drafting uses it within strict timeout and token caps;
otherwise, local development may use DeterministicFallbackAIAdapter. Secure
environments must disable that fallback so provider failures are explicit.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path

import httpx

from app.core.config import get_settings

from .schemas import AIProviderType, AIStatusResponse
from .taxonomy import resolve_hs_suggestions

DEFAULT_OLLAMA_EXE = Path(r"C:\Users\shand\AppData\Local\Programs\Ollama\ollama.exe")
MAX_PROMPT_CHARS = 4000
DEFAULT_TIMEOUT_SECONDS = 12.0


class BaseAIAdapter(ABC):
    """Abstract interface for optional AI text & trade-intelligence assistance."""

    provider_name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this provider is configured and currently reachable."""

    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        max_tokens: int = 350,
    ) -> str:
        """Generate a bounded text completion."""


class AIProviderUnavailableError(RuntimeError):
    """Raised when the configured live provider cannot serve a request."""


class DeterministicFallbackAIAdapter(BaseAIAdapter):
    """Zero-key, zero-network deterministic adapter for all core marketplace AI tasks."""

    provider_name = "deterministic"

    def is_available(self) -> bool:
        return True

    def complete(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        max_tokens: int = 350,
    ) -> str:
        cleaned = " ".join((prompt or "").strip().split())[:600]
        suggestions = resolve_hs_suggestions(cleaned, limit=3)
        if suggestions:
            hs_lines = "; ".join(
                f"HS {s['hs_code']} ({s['description']}, category: {s['category']})"
                for s in suggestions
            )
            return (
                f"[Deterministic Trade Intelligence] Query analysis: {hs_lines}. "
                "Verify HS classification, phytosanitary requirements, and registry credentials before confirming trade."
            )
        return (
            "[Deterministic Trade Intelligence] Summary prepared without external AI keys. "
            f"Focus context: {cleaned[:240]}"
        )


class OllamaAIAdapter(BaseAIAdapter):
    """Local Ollama adapter (e.g., C:\\Users\\shand\\AppData\\Local\\Programs\\Ollama\\ollama.exe)."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL", "llama3.2:3b")
        self.timeout_seconds = timeout_seconds
        self.provider_name = f"ollama:{self.model}"

    @staticmethod
    def binary_present() -> bool:
        custom = os.getenv("OLLAMA_EXE_PATH", "").strip()
        if custom:
            return Path(custom).exists()
        return DEFAULT_OLLAMA_EXE.exists()

    def is_available(self) -> bool:
        if os.getenv("AGROVERSE_DISABLE_OLLAMA", "").strip().lower() in {"1", "true", "yes"}:
            return False
        try:
            import httpx

            resp = httpx.get(f"{self.base_url}/api/tags", timeout=2.0)
            if resp.status_code != 200:
                return False
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
            if not models:
                return False
            return any(self.model == m or m.startswith(self.model.split(":")[0]) for m in models)
        except (httpx.HTTPError, ValueError, OSError):
            return False

    def complete(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        max_tokens: int = 350,
    ) -> str:
        if os.getenv("AGROVERSE_DISABLE_OLLAMA", "").strip().lower() in {"1", "true", "yes"}:
            raise AIProviderUnavailableError("Ollama is disabled")
        import httpx

        bounded_prompt = (prompt or "")[:MAX_PROMPT_CHARS]
        bounded_tokens = min(max(32, max_tokens), 512)
        payload = {
            "model": self.model,
            "prompt": bounded_prompt,
            "system": system_prompt[:1000] if system_prompt else "You are an agricultural B2B trade intelligence assistant.",
            "stream": False,
            "options": {
                "num_predict": bounded_tokens,
                "temperature": 0.2,
            },
        }
        resp = httpx.post(
            f"{self.base_url}/api/generate",
            json=payload,
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        text = str(data.get("response", "")).strip()
        if not text:
            raise ValueError("Empty response from Ollama")
        return text


class OpenAICompatibleAIAdapter(BaseAIAdapter):
    """Optional OpenAI-compatible HTTP chat completions adapter (configured via env)."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = (base_url or os.getenv("OPENAI_COMPAT_BASE_URL", "")).rstrip("/")
        self._api_key = api_key if api_key is not None else os.getenv("OPENAI_COMPAT_API_KEY", "")
        self.model = model or os.getenv("OPENAI_COMPAT_MODEL", "gpt-4o-mini")
        self.timeout_seconds = timeout_seconds
        self.provider_name = f"openai_compatible:{self.model}"

    def is_available(self) -> bool:
        return bool(get_settings().ASK_ALLOW_PAID_PROVIDERS and self.base_url and self._api_key.strip())

    def complete(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        max_tokens: int = 350,
    ) -> str:
        if not self.is_available():
            raise RuntimeError("OpenAI-compatible provider is not configured")
        import httpx

        bounded_prompt = (prompt or "")[:MAX_PROMPT_CHARS]
        bounded_tokens = min(max(32, max_tokens), 512)
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt[:1000]})
        messages.append({"role": "user", "content": bounded_prompt})

        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": bounded_tokens,
                "temperature": 0.2,
            },
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise ValueError("No completion choices returned")
        content = choices[0].get("message", {}).get("content", "")
        text = str(content).strip()
        if not text:
            raise ValueError("Empty content returned by OpenAI-compatible endpoint")
        return text


class AIAdapterManager:
    """Resolve the configured provider without hiding secure-environment failures."""

    def __init__(
        self,
        *,
        mode: AIProviderType | None = None,
        ollama: OllamaAIAdapter | None = None,
        openai_compat: OpenAICompatibleAIAdapter | None = None,
        deterministic: DeterministicFallbackAIAdapter | None = None,
    ) -> None:
        env_mode = os.getenv("AGROVERSE_AI_PROVIDER", "auto").strip().lower()
        if mode is not None:
            self.mode = mode
        else:
            try:
                self.mode = AIProviderType(env_mode)
            except ValueError:
                self.mode = AIProviderType.AUTO
        self.ollama = ollama or OllamaAIAdapter()
        self.openai_compat = openai_compat or OpenAICompatibleAIAdapter()
        self.deterministic = deterministic or DeterministicFallbackAIAdapter()
        raw_fallback = os.getenv("AI_ALLOW_DETERMINISTIC_FALLBACK")
        if raw_fallback is None:
            raw_env = os.getenv("APP_ENV", "development").strip().lower()
            self.allow_deterministic_fallback = raw_env in {"development", "test"}
        else:
            self.allow_deterministic_fallback = raw_fallback.strip().lower() in {"1", "true", "yes", "on"}

    def _unavailable_provider(self) -> str:
        return {
            AIProviderType.OLLAMA: self.ollama.provider_name,
            AIProviderType.OPENAI_COMPATIBLE: self.openai_compat.provider_name,
            AIProviderType.AUTO: "auto",
        }.get(self.mode, self.mode.value)

    def resolve_adapter(self) -> BaseAIAdapter:
        if self.mode == AIProviderType.DETERMINISTIC:
            return self.deterministic
        if self.mode == AIProviderType.OLLAMA:
            if self.ollama.is_available():
                return self.ollama
            return self.deterministic if self.allow_deterministic_fallback else self.ollama
        if self.mode == AIProviderType.OPENAI_COMPATIBLE:
            if self.openai_compat.is_available():
                return self.openai_compat
            return self.deterministic if self.allow_deterministic_fallback else self.openai_compat

        # AUTO mode: prefer configured OpenAI-compatible if explicitly configured, then local Ollama, else deterministic.
        if self.openai_compat.is_available():
            return self.openai_compat
        if self.ollama.is_available():
            return self.ollama
        return self.deterministic if self.allow_deterministic_fallback else self.deterministic

    def get_status(self, organization_id: str | None = None) -> AIStatusResponse:
        deterministic = self.mode == AIProviderType.DETERMINISTIC
        ollama_ok = False if deterministic else self.ollama.is_available()
        openai_ok = False if deterministic else self.openai_compat.is_available()
        active = self.resolve_adapter()
        active_provider = active.provider_name
        live_provider_available = (
            (self.mode == AIProviderType.OLLAMA and ollama_ok)
            or (self.mode == AIProviderType.OPENAI_COMPATIBLE and openai_ok)
            or (self.mode == AIProviderType.AUTO and (openai_ok or ollama_ok))
            or deterministic
        )
        if not self.allow_deterministic_fallback and not live_provider_available:
            active_provider = f"unavailable:{self._unavailable_provider()}"
        return AIStatusResponse(
            configured_mode=self.mode,
            active_provider=active_provider,
            ollama_available=ollama_ok,
            ollama_model=self.ollama.model if ollama_ok else None,
            openai_compatible_configured=openai_ok,
            deterministic_fallback_ready=self.allow_deterministic_fallback,
            requires_api_key_for_core_flows=not (self.allow_deterministic_fallback or deterministic),
        )

    def generate_safe(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        max_tokens: int = 350,
        use_ai: bool = True,
        organization_id: str | None = None,
        request_type: str = "research",
    ) -> tuple[str, str]:
        """Return a completion, or raise an explicit provider error in secure mode."""
        if not use_ai:
            if not self.allow_deterministic_fallback and self.mode != AIProviderType.DETERMINISTIC:
                raise AIProviderUnavailableError(
                    "AI generation was disabled because AI_ALLOW_DETERMINISTIC_FALLBACK is false."
                )
            return (
                self.deterministic.complete(prompt, system_prompt=system_prompt, max_tokens=max_tokens),
                self.deterministic.provider_name,
            )

        adapter = self.resolve_adapter()
        if adapter is self.deterministic and not self.allow_deterministic_fallback:
            raise AIProviderUnavailableError(
                f"Configured AI provider '{self._unavailable_provider()}' is unavailable; no deterministic fallback is enabled."
            )
        try:
            text = adapter.complete(prompt, system_prompt=system_prompt, max_tokens=max_tokens)
            return text, adapter.provider_name
        except (httpx.HTTPError, TimeoutError, RuntimeError, ValueError, OSError, KeyError) as exc:
            if not self.allow_deterministic_fallback:
                raise AIProviderUnavailableError(
                    f"Configured AI provider '{adapter.provider_name}' failed: {type(exc).__name__}; no deterministic fallback is enabled."
                ) from exc
            fallback_text = self.deterministic.complete(
                prompt,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
            )
            return fallback_text, self.deterministic.provider_name
