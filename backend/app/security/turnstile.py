"""Cloudflare Turnstile challenge verification adapter with local test mode and replay protection."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger("agroverse.security.turnstile")


@dataclass(frozen=True, slots=True)
class TurnstileResult:
    """Structured outcome of validating a Turnstile challenge response."""

    success: bool
    reason: str
    mode: str
    error_codes: tuple[str, ...] = ()
    degraded: bool = False


class TurnstileVerificationError(Exception):
    """Raised when Turnstile verification fails or is unavailable under fail-closed policy."""

    def __init__(self, result: TurnstileResult, status_code: int = 403) -> None:
        self.result = result
        self.status_code = status_code
        super().__init__(f"Turnstile verification failed ({result.reason}).")


class TurnstileVerifier:
    """Turnstile verification adapter supporting live siteverify and deterministic local testing."""

    def __init__(
        self,
        *,
        mode: str = "local_test",
        secret_key: str = "",
        siteverify_url: str = "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        timeout_seconds: float = 5.0,
        fail_closed: bool = True,
        replay_ttl_seconds: int = 600,
        clock: Callable[[], float] = time.monotonic,
        http_post: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
    ) -> None:
        self.mode = mode.strip().lower()
        self.secret_key = secret_key
        self.siteverify_url = siteverify_url
        self.timeout_seconds = timeout_seconds
        self.fail_closed = fail_closed
        self.replay_ttl_seconds = replay_ttl_seconds
        self._clock = clock
        self._http_post = http_post or self._default_http_post
        self._used_tokens: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _default_http_post(url: str, form_data: dict[str, str], timeout: float) -> dict[str, Any]:
        encoded = urllib.parse.urlencode(form_data).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=encoded,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - configured HTTPS siteverify URL
            body = resp.read().decode("utf-8")
        return json.loads(body)

    def _prune_and_check_replay(self, token: str) -> bool:
        """Return True if token was already used inside replay_ttl_seconds; otherwise record it."""
        now = self._clock()
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            expired = [k for k, exp in self._used_tokens.items() if exp <= now]
            for k in expired:
                del self._used_tokens[k]
            if digest in self._used_tokens:
                return True
            self._used_tokens[digest] = now + self.replay_ttl_seconds
            return False

    def verify(self, token: str | None, *, remote_ip: str | None = None) -> TurnstileResult:
        """Validate a Turnstile challenge token without raising."""
        if self.mode == "off":
            return TurnstileResult(success=True, reason="disabled", mode="off")

        cleaned = (token or "").strip()
        if not cleaned:
            return TurnstileResult(
                success=False,
                reason="missing_token",
                mode=self.mode,
                error_codes=("missing-input-response",),
            )

        if len(cleaned) < 8 or len(cleaned) > 2048:
            return TurnstileResult(
                success=False,
                reason="invalid_challenge",
                mode=self.mode,
                error_codes=("invalid-input-response",),
            )

        if self.mode == "local_test":
            return self._verify_local_test(cleaned)

        if self.mode == "live":
            return self._verify_live(cleaned, remote_ip=remote_ip)

        return TurnstileResult(
            success=False,
            reason="unsupported_mode",
            mode=self.mode,
            error_codes=("invalid-configuration",),
        )

    def _verify_local_test(self, token: str) -> TurnstileResult:
        lowered = token.lower()
        if lowered.startswith(("invalid-", "fail-", "bad-")):
            return TurnstileResult(
                success=False,
                reason="invalid_challenge",
                mode="local_test",
                error_codes=("invalid-input-response",),
            )
        if lowered.startswith("outage-"):
            if self.fail_closed:
                return TurnstileResult(
                    success=False,
                    reason="verifier_outage",
                    mode="local_test",
                    error_codes=("internal-error",),
                )
            logger.warning("Turnstile outage simulated under fail-open degradation")
            return TurnstileResult(
                success=True,
                reason="outage_degraded_allow",
                mode="local_test",
                degraded=True,
            )

        if self._prune_and_check_replay(token):
            return TurnstileResult(
                success=False,
                reason="replayed_challenge",
                mode="local_test",
                error_codes=("timeout-or-duplicate",),
            )

        return TurnstileResult(success=True, reason="verified", mode="local_test")

    def _verify_live(self, token: str, *, remote_ip: str | None) -> TurnstileResult:
        if not self.secret_key:
            return TurnstileResult(
                success=False,
                reason="missing_secret_key",
                mode="live",
                error_codes=("missing-input-secret",),
            )

        if self._prune_and_check_replay(token):
            return TurnstileResult(
                success=False,
                reason="replayed_challenge",
                mode="live",
                error_codes=("timeout-or-duplicate",),
            )

        payload: dict[str, str] = {"secret": self.secret_key, "response": token}
        if remote_ip:
            payload["remoteip"] = remote_ip

        try:
            response = self._http_post(self.siteverify_url, payload, self.timeout_seconds)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            logger.warning("Turnstile siteverify unavailable", extra={"extra_fields": {"error": str(exc)}})
            if self.fail_closed:
                return TurnstileResult(
                    success=False,
                    reason="verifier_outage",
                    mode="live",
                    error_codes=("verifier-unreachable",),
                )
            return TurnstileResult(
                success=True,
                reason="outage_degraded_allow",
                mode="live",
                degraded=True,
            )

        ok = bool(response.get("success", False))
        codes = tuple(str(c) for c in response.get("error-codes", []) or [])
        if not ok:
            return TurnstileResult(
                success=False,
                reason="invalid_challenge",
                mode="live",
                error_codes=codes or ("invalid-input-response",),
            )
        return TurnstileResult(success=True, reason="verified", mode="live")

    def require(self, token: str | None, *, remote_ip: str | None = None) -> TurnstileResult:
        """Verify Turnstile token or raise TurnstileVerificationError with HTTP status hint."""
        result = self.verify(token, remote_ip=remote_ip)
        if not result.success:
            status = 503 if result.reason in {"verifier_outage", "missing_secret_key"} else 403
            raise TurnstileVerificationError(result, status_code=status)
        return result

    def clear_replay_cache(self) -> None:
        """Reset recorded single-use tokens (for isolated test setup)."""
        with self._lock:
            self._used_tokens.clear()
