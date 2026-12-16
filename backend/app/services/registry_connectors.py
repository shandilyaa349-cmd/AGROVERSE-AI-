"""Authorized government/partner registry verification connectors (DGFT IEC, GSTIN, APEDA e-RCMC).

Invariants:
- Never bypass CAPTCHAs, authentication, or source restrictions.
- Never fabricate verification results when credentials/endpoints are unconfigured.
- Explicitly distinguish `verified`, `unverified`, and `unavailable`.
- Enforce SSRF validation, bounded timeouts, structured retries, and TTL caching.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import get_settings
from app.security.ask_guards import SSRFBlockedError, validate_public_url

_CACHE_TTL_SECONDS = 300.0
_CACHE_MAX_ENTRIES = 128
_CONNECTOR_TIMEOUT_SECONDS = 8.0
_MAX_RETRIES = 2

_GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_IEC_PATTERN = re.compile(r"^[A-Z0-9]{10}$")
_APEDA_PATTERN = re.compile(r"^[A-Z0-9\-/]{4,40}$")


@dataclass(frozen=True)
class RegistryConnectorInfo:
    verification_type: str
    label: str
    configured: bool
    status: str  # "available" | "unavailable"
    official_portal_url: str
    reason: str
    checked_at: datetime


@dataclass(frozen=True)
class RegistryLookupOutcome:
    verification_type: str
    status: str  # "verified" | "unverified" | "unavailable"
    connector_configured: bool
    official_portal_url: str
    checked_at: datetime
    verified_at: datetime | None = None
    message: str = ""
    raw_summary: dict[str, Any] = field(default_factory=dict)


class BaseRegistryConnector:
    """Base connector for authorized external registry APIs."""

    verification_type: str = "BUSINESS_REGISTRY"
    label: str = "Business Registry"
    official_portal_url: str = "https://www.dgft.gov.in/"
    base_url_env: str = "REGISTRY_API_BASE_URL"
    api_key_env: str = "REGISTRY_API_KEY"
    api_path_env: str = "REGISTRY_API_PATH"

    _cache: OrderedDict[tuple[str, str], tuple[float, RegistryLookupOutcome]] = OrderedDict()
    _cache_lock = threading.Lock()

    @classmethod
    def clear_cache(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    def _read_config(self) -> tuple[str, str, str]:
        settings = get_settings()

        def _get(name: str) -> str:
            env_val = os.getenv(name)
            if env_val is not None:
                return env_val.strip()
            return str(getattr(settings, name, "") or "").strip()

        base_url = _get(self.base_url_env)
        api_key = _get(self.api_key_env)
        api_path = _get(self.api_path_env)
        if not (base_url and api_key and api_path) and self.base_url_env != "REGISTRY_API_BASE_URL":
            fb_base = _get("REGISTRY_API_BASE_URL")
            fb_key = _get("REGISTRY_API_KEY")
            fb_path = _get("REGISTRY_API_PATH")
            if fb_base and fb_key and fb_path:
                return fb_base, fb_key, fb_path
        return base_url, api_key, api_path

    def is_configured(self) -> bool:
        base_url, api_key, api_path = self._read_config()
        return bool(base_url and api_key and api_path)

    def validate_format(self, identifier_value: str) -> tuple[bool, str]:
        cleaned = (identifier_value or "").strip()
        if len(cleaned) < 4:
            return False, "Identifier is too short."
        return True, cleaned

    def get_status(self) -> RegistryConnectorInfo:
        now = datetime.now(timezone.utc)
        configured = self.is_configured()
        return RegistryConnectorInfo(
            verification_type=self.verification_type,
            label=self.label,
            configured=configured,
            status="available" if configured else "unavailable",
            official_portal_url=self.official_portal_url,
            reason=(
                "Authorized registry API endpoint and credentials are configured."
                if configured
                else (
                    "Authorized external registry API credentials/endpoints are not configured; "
                    "submit manual documentary evidence for compliance review."
                )
            ),
            checked_at=now,
        )

    def lookup(
        self,
        *,
        identifier_value: str,
        company_name: str | None = None,
        country_code: str = "IN",
        use_cache: bool = True,
    ) -> RegistryLookupOutcome:
        now = datetime.now(timezone.utc)
        valid_fmt, normalized = self.validate_format(identifier_value)
        if not valid_fmt:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unverified",
                connector_configured=self.is_configured(),
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=normalized,
                raw_summary={"reason": "invalid_identifier_format"},
            )

        base_url, api_key, api_path = self._read_config()
        if not (base_url and api_key and api_path):
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unavailable",
                connector_configured=False,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=(
                    f"{self.label} external verification source is unavailable "
                    "(authorized API credentials/endpoint not configured). Manual evidence review is required."
                ),
                raw_summary={"reason": "connector_not_configured"},
            )

        cache_key = (self.verification_type, normalized.upper())
        if use_cache:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    cached_at, outcome = cached
                    if time.monotonic() - cached_at <= _CACHE_TTL_SECONDS:
                        self._cache.move_to_end(cache_key)
                        return outcome
                    self._cache.pop(cache_key, None)

        endpoint = f"{base_url.rstrip('/')}/{api_path.lstrip('/')}"
        try:
            validate_public_url(endpoint)
        except SSRFBlockedError as exc:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unavailable",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=f"Configured registry endpoint blocked by SSRF policy: {exc}",
                raw_summary={"reason": "ssrf_blocked"},
            )

        last_exc: Exception | None = None
        response: httpx.Response | None = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                response = httpx.get(
                    endpoint,
                    params={
                        "registration_id": normalized,
                        "company_name": company_name or "",
                        "registry_type": self.verification_type,
                        "country_code": country_code.strip().upper(),
                    },
                    headers={"X-API-Key": api_key, "Accept": "application/json"},
                    timeout=_CONNECTOR_TIMEOUT_SECONDS,
                )
                if response.status_code >= 500 and attempt < _MAX_RETRIES:
                    time.sleep(0.15 * (attempt + 1))
                    continue
                break
            except (httpx.HTTPError, OSError) as exc:
                last_exc = exc
                if attempt < _MAX_RETRIES:
                    time.sleep(0.15 * (attempt + 1))
                    continue

        if response is None:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unavailable",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=f"{self.label} connector request failed ({type(last_exc).__name__ if last_exc else 'error'}).",
                raw_summary={"reason": "external_request_failed"},
            )

        if response.status_code == 404:
            outcome = RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unverified",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=f"Identifier not found in authorized {self.label} registry.",
                raw_summary={"http_status": 404, "provider": "authorized_registry_api"},
            )
        elif response.status_code >= 400:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unavailable",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=f"{self.label} connector returned HTTP {response.status_code}.",
                raw_summary={"http_status": response.status_code},
            )
        else:
            try:
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ValueError("Registry response must be a JSON object")
            except (ValueError, TypeError) as exc:
                return RegistryLookupOutcome(
                    verification_type=self.verification_type,
                    status="unavailable",
                    connector_configured=True,
                    official_portal_url=self.official_portal_url,
                    checked_at=now,
                    message=f"{self.label} connector returned invalid JSON ({type(exc).__name__}).",
                    raw_summary={"reason": "invalid_json"},
                )

            outcome = self._interpret_payload(payload=payload, now=now)

        if use_cache and outcome.status in {"verified", "unverified"}:
            with self._cache_lock:
                self._cache[cache_key] = (time.monotonic(), outcome)
                self._cache.move_to_end(cache_key)
                while len(self._cache) > _CACHE_MAX_ENTRIES:
                    self._cache.popitem(last=False)
        return outcome

    def _interpret_payload(self, *, payload: dict[str, Any], now: datetime) -> RegistryLookupOutcome:
        raw_status = str(
            payload.get("status")
            or payload.get("verification_status")
            or payload.get("registration_status")
            or ""
        ).strip().lower()
        explicit_valid = payload.get("isValid")
        if explicit_valid is None:
            explicit_valid = payload.get("valid")
        if explicit_valid is None:
            explicit_valid = payload.get("verified")

        truthy = explicit_valid is True or (
            isinstance(explicit_valid, str)
            and explicit_valid.strip().lower() in {"true", "valid", "verified", "active"}
        )
        falsy = explicit_valid is False or (
            isinstance(explicit_valid, str)
            and explicit_valid.strip().lower() in {"false", "invalid", "not_found", "revoked", "expired"}
        )
        if raw_status in {"verified", "valid", "active", "registered"}:
            truthy = True
        elif raw_status in {"not_found", "invalid", "revoked", "expired", "rejected"}:
            falsy = True

        safe_summary = {
            "provider": "authorized_registry_api",
            "status": raw_status or None,
            "entity_name": payload.get("name") or payload.get("company_name") or payload.get("legal_name"),
        }
        if truthy and not falsy:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="verified",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                verified_at=now,
                message=f"Verified via authorized {self.label} connector.",
                raw_summary=safe_summary,
            )
        if falsy:
            return RegistryLookupOutcome(
                verification_type=self.verification_type,
                status="unverified",
                connector_configured=True,
                official_portal_url=self.official_portal_url,
                checked_at=now,
                message=f"Rejected / not active in authorized {self.label} connector.",
                raw_summary=safe_summary,
            )
        return RegistryLookupOutcome(
            verification_type=self.verification_type,
            status="unavailable",
            connector_configured=True,
            official_portal_url=self.official_portal_url,
            checked_at=now,
            message=(
                f"{self.label} connector responded without an explicit verified/invalid determination; "
                "manual evidence review is required."
            ),
            raw_summary=safe_summary,
        )


class DGFTIECConnector(BaseRegistryConnector):
    verification_type = "IEC_DGFT"
    label = "DGFT Importer-Exporter Code (IEC)"
    official_portal_url = "https://www.dgft.gov.in/"
    base_url_env = "DGFT_REGISTRY_API_BASE_URL"
    api_key_env = "DGFT_REGISTRY_API_KEY"
    api_path_env = "DGFT_REGISTRY_API_PATH"

    def validate_format(self, identifier_value: str) -> tuple[bool, str]:
        cleaned = re.sub(r"\s+", "", (identifier_value or "").strip().upper())
        if not _IEC_PATTERN.match(cleaned):
            return False, "DGFT IEC must be a 10-character alphanumeric code."
        return True, cleaned


class GSTINConnector(BaseRegistryConnector):
    verification_type = "GSTIN"
    label = "GSTIN Tax Registration"
    official_portal_url = "https://www.gst.gov.in/"
    base_url_env = "GSTIN_REGISTRY_API_BASE_URL"
    api_key_env = "GSTIN_REGISTRY_API_KEY"
    api_path_env = "GSTIN_REGISTRY_API_PATH"

    def validate_format(self, identifier_value: str) -> tuple[bool, str]:
        cleaned = re.sub(r"\s+", "", (identifier_value or "").strip().upper())
        if not _GSTIN_PATTERN.match(cleaned):
            return False, "GSTIN must match the 15-character alphanumeric GST format."
        return True, cleaned


class APEDARCMCConnector(BaseRegistryConnector):
    verification_type = "APEDA_ERCMC"
    label = "APEDA e-RCMC Exporter Registry"
    official_portal_url = "https://apeda.gov.in/"
    base_url_env = "APEDA_REGISTRY_API_BASE_URL"
    api_key_env = "APEDA_REGISTRY_API_KEY"
    api_path_env = "APEDA_REGISTRY_API_PATH"

    def validate_format(self, identifier_value: str) -> tuple[bool, str]:
        cleaned = re.sub(r"\s+", "", (identifier_value or "").strip().upper())
        if not _APEDA_PATTERN.match(cleaned):
            return False, "APEDA e-RCMC identifier must be 4-40 alphanumeric/dash characters."
        return True, cleaned


class GenericRegistryConnector(BaseRegistryConnector):
    def __init__(self, verification_type: str) -> None:
        self.verification_type = verification_type
        self.label = verification_type.replace("_", " ").title()


_CONNECTORS: dict[str, BaseRegistryConnector] = {
    "IEC_DGFT": DGFTIECConnector(),
    "GSTIN": GSTINConnector(),
    "APEDA_ERCMC": APEDARCMCConnector(),
}


def get_registry_connector(verification_type: str) -> BaseRegistryConnector:
    key = verification_type.strip().upper()
    return _CONNECTORS.get(key) or GenericRegistryConnector(key)


def list_registry_connector_statuses() -> list[RegistryConnectorInfo]:
    return [
        _CONNECTORS["IEC_DGFT"].get_status(),
        _CONNECTORS["GSTIN"].get_status(),
        _CONNECTORS["APEDA_ERCMC"].get_status(),
    ]
