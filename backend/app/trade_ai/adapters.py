"""Authorized trade data source adapters (APEDA, DGFT, UN Comtrade, FAOSTAT, Opt-In Directory).

Design principles:
1. Strictly distinguish aggregate trade flows (macro stats) from opt-in/permitted buyer contacts.
2. Zero fabricated companies, contacts, certifications, or demand.
3. Clear provenance, license, terms, and rate-limit enforcement on every adapter.
4. Both manual-import mode (works out of the box with zero keys) and live-when-configured mode.
"""

from __future__ import annotations

import os
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Any

from .schemas import (
    AdapterFetchResult,
    AdapterMode,
    AdapterStatus,
    AggregateTradeFlow,
    DataCategory,
    DataSourceId,
    PermittedContactRecord,
    ProvenanceMetadata,
    RateLimitPolicy,
)
from .taxonomy import (
    NonAgriculturalGoodsError,
    normalize_hs_digits,
    validate_agricultural_item,
)

# UN Comtrade's v1 endpoints use its reporter/partner numeric codes.  These are
# usually ISO numeric values, but some current statistical territories differ
# (notably India=699 while 356 is the expired pre-1975 territory).  The product
# accepts ISO-2/ISO-3 input, so normalize the common corridors here. Numeric
# values are passed through; unknown alpha codes fail safely at the provider.
_COMTRADE_CODE_BY_ISO = {
    "AE": "784", "ARE": "784", "DE": "276", "DEU": "276",
    "GB": "826", "GBR": "826", "IN": "699", "IND": "699",
    "NL": "528", "NLD": "528", "US": "842", "USA": "842",
    "CN": "156", "CHN": "156", "SG": "702", "SGP": "702",
    "SA": "682", "SAU": "682", "JP": "392", "JPN": "392",
    "WORLD": "0", "WLD": "0",
}


def _comtrade_country_code(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().upper()
    if normalized.isdigit():
        return normalized
    return _COMTRADE_CODE_BY_ISO.get(normalized, normalized)


class SlidingWindowRateLimiter:
    """Thread-safe per-minute and per-day sliding window rate limiter."""

    def __init__(self, policy: RateLimitPolicy) -> None:
        self.policy = policy
        self._lock = threading.Lock()
        self._minute_hits: deque[float] = deque()
        self._day_hits: deque[float] = deque()

    def _prune(self, now: float) -> None:
        while self._minute_hits and now - self._minute_hits[0] >= 60.0:
            self._minute_hits.popleft()
        while self._day_hits and now - self._day_hits[0] >= 86400.0:
            self._day_hits.popleft()

    def try_acquire(self) -> bool:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            if len(self._minute_hits) >= self.policy.requests_per_minute:
                return False
            if len(self._day_hits) >= self.policy.requests_per_day:
                return False
            self._minute_hits.append(now)
            self._day_hits.append(now)
            return True

    def remaining(self) -> tuple[int, int]:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            rem_min = max(0, self.policy.requests_per_minute - len(self._minute_hits))
            rem_day = max(0, self.policy.requests_per_day - len(self._day_hits))
            return rem_min, rem_day


class BaseTradeDataAdapter(ABC):
    """Abstract adapter for an authorized trade data source."""

    source_id: DataSourceId
    source_name: str
    source_url: str
    data_category: DataCategory
    provides_contact_data: bool
    supports_live_api: bool
    license_name: str
    terms_summary: str
    rate_limit_policy: RateLimitPolicy

    def __init__(self) -> None:
        self.rate_limiter = SlidingWindowRateLimiter(self.rate_limit_policy)

    @abstractmethod
    def is_live_configured(self) -> bool:
        """Return True only when explicit credentials/permission flags for live API access are set."""

    def build_provenance(
        self,
        *,
        mode: AdapterMode,
        dataset_id: str,
        is_demo: bool = False,
        notes: str | None = None,
    ) -> ProvenanceMetadata:
        return ProvenanceMetadata(
            source_id=self.source_id,
            source_name=self.source_name,
            source_url=self.source_url,
            dataset_id=dataset_id,
            license_name=self.license_name,
            terms_summary=self.terms_summary,
            mode=mode,
            data_category=self.data_category,
            is_demo=is_demo,
            notes=notes,
        )

    def get_status(self) -> AdapterStatus:
        live = self.is_live_configured()
        rem_min, rem_day = self.rate_limiter.remaining()
        return AdapterStatus(
            source_id=self.source_id,
            source_name=self.source_name,
            source_url=self.source_url,
            data_category=self.data_category,
            provides_contact_data=self.provides_contact_data,
            supports_live_api=self.supports_live_api,
            live_configured=live,
            active_mode=AdapterMode.LIVE_WHEN_CONFIGURED if live else AdapterMode.MANUAL_IMPORT,
            license_name=self.license_name,
            terms_summary=self.terms_summary,
            rate_limit=self.rate_limit_policy,
            remaining_minute_quota=rem_min,
            remaining_day_quota=rem_day,
        )

    def import_manual_flows(
        self,
        records: list[dict[str, Any]],
        *,
        dataset_id: str | None = None,
        is_demo: bool = False,
    ) -> AdapterFetchResult:
        """Validate and normalize manually imported aggregate trade statistics."""
        if self.provides_contact_data:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="rejected",
                mode=AdapterMode.MANUAL_IMPORT,
                message="This adapter handles opt-in contacts, not aggregate trade flows.",
                rejected_count=len(records),
            )

        provenance = self.build_provenance(
            mode=AdapterMode.MANUAL_IMPORT,
            dataset_id=dataset_id or f"{self.source_id.value}-manual-import",
            is_demo=is_demo,
            notes="Aggregate statistics only; contains zero company or buyer contact PII.",
        )

        flows: list[AggregateTradeFlow] = []
        errors: list[str] = []
        rejected = 0

        for idx, raw in enumerate(records):
            try:
                hs_code = normalize_hs_digits(str(raw.get("hs_code", "")))
                commodity = str(raw.get("commodity_name") or raw.get("commodity") or "").strip()
                category = validate_agricultural_item(
                    hs_code=hs_code,
                    category=raw.get("category"),
                    product_name=commodity,
                )
                flow = AggregateTradeFlow(
                    commodity_name=commodity or f"HS {hs_code}",
                    hs_code=hs_code,
                    category=category,
                    reporter_country=str(raw["reporter_country"]).strip().upper(),
                    partner_country=str(raw["partner_country"]).strip().upper(),
                    trade_flow=str(raw.get("trade_flow", "export")).strip().lower(),
                    period_year=int(raw["period_year"]),
                    period_month=int(raw["period_month"]) if raw.get("period_month") else None,
                    quantity=float(raw["quantity"]) if raw.get("quantity") is not None else None,
                    quantity_unit=raw.get("quantity_unit"),
                    value_usd=float(raw["value_usd"]) if raw.get("value_usd") is not None else None,
                    provenance=provenance,
                )
                flows.append(flow)
            except (KeyError, TypeError, ValueError, NonAgriculturalGoodsError) as exc:
                rejected += 1
                errors.append(f"row[{idx}]: {exc}")

        status = "ok" if flows else "rejected"
        return AdapterFetchResult(
            source_id=self.source_id,
            status=status,
            mode=AdapterMode.MANUAL_IMPORT,
            message=f"Imported {len(flows)} agricultural aggregate flow(s); rejected {rejected}.",
            flows=flows,
            rejected_count=rejected,
            errors=errors,
        )

    def fetch_live_flows(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None = None,
        period_year: int = 2025,
    ) -> AdapterFetchResult:
        """Fetch live aggregate flows ONLY when explicitly configured and rate-limited."""
        try:
            validate_agricultural_item(hs_code=hs_code)
        except NonAgriculturalGoodsError as exc:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="rejected",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=str(exc),
                rejected_count=1,
                errors=[str(exc)],
            )

        if not self.supports_live_api or not self.is_live_configured():
            return AdapterFetchResult(
                source_id=self.source_id,
                status="not_configured",
                mode=AdapterMode.MANUAL_IMPORT,
                message=(
                    f"{self.source_name} live API is not configured or requires official portal approval. "
                    "Use manual CSV/JSON import with provenance or configure permitted credentials."
                ),
            )

        if not self.rate_limiter.try_acquire():
            return AdapterFetchResult(
                source_id=self.source_id,
                status="rate_limited",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=f"Rate limit exceeded for {self.source_name}. Retry after window resets.",
            )

        return self._perform_live_fetch(
            hs_code=normalize_hs_digits(hs_code),
            reporter_country=reporter_country.strip().upper(),
            partner_country=partner_country.strip().upper() if partner_country else None,
            period_year=period_year,
        )

    def _perform_live_fetch(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None,
        period_year: int,
    ) -> AdapterFetchResult:
        return AdapterFetchResult(
            source_id=self.source_id,
            status="not_configured",
            mode=AdapterMode.MANUAL_IMPORT,
            message=f"Live fetch hook is not active for {self.source_name}; use manual import.",
        )


class APEDAAdapter(BaseTradeDataAdapter):
    """APEDA AgriXchange / India agricultural export statistics adapter (aggregate only)."""

    source_id = DataSourceId.APEDA
    source_name = "APEDA AgriXchange (India)"
    source_url = "https://agriexchange.apeda.gov.in/India/Home/QuickReports"
    data_category = DataCategory.AGGREGATE_TRADE_FLOW
    provides_contact_data = False
    supports_live_api = True
    license_name = "Government of India / APEDA Portal Terms (Public Aggregate Statistics)"
    terms_summary = (
        "Aggregate commodity export statistics by HS code and destination country; "
        "no automated scraping of private exporter/importer contact lists."
    )
    rate_limit_policy = RateLimitPolicy(
        requests_per_minute=10,
        requests_per_day=200,
        burst_limit=2,
        notes="Conservative rate cap for configured APEDA endpoint.",
    )

    def is_live_configured(self) -> bool:
        # APEDA publishes AgriExchange reports, not a documented open JSON
        # endpoint.  A live request is therefore allowed only when an
        # authorized operator supplies the endpoint path as well as credentials.
        return bool(
            os.getenv("APEDA_API_BASE_URL", "").strip()
            and os.getenv("APEDA_API_KEY", "").strip()
            and os.getenv("APEDA_API_PATH", "").strip()
        )

    def _perform_live_fetch(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None,
        period_year: int,
    ) -> AdapterFetchResult:
        import httpx

        base_url = os.environ["APEDA_API_BASE_URL"].rstrip("/")
        api_key = os.environ["APEDA_API_KEY"]
        api_path = os.environ["APEDA_API_PATH"].strip().lstrip("/")
        try:
            resp = httpx.get(
                f"{base_url}/{api_path}",
                params={
                    "hs_code": hs_code,
                    "reporter": reporter_country,
                    "partner": partner_country or "",
                    "year": period_year,
                },
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=10.0,
            )
            resp.raise_for_status()
            payload = resp.json()
            records = payload.get("records", []) if isinstance(payload, dict) else []
            imported = self.import_manual_flows(records, dataset_id=f"apeda-live-{period_year}")
            imported.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            for flow in imported.flows:
                flow.provenance.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            return imported
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="error",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=f"APEDA live request failed safely: {type(exc).__name__}",
                errors=[type(exc).__name__],
            )


class DGFTAdapter(BaseTradeDataAdapter):
    """DGFT India TradeStat / EXIM aggregate statistics adapter (aggregate only)."""

    source_id = DataSourceId.DGFT
    source_name = "DGFT TradeStat (Directorate General of Foreign Trade, India)"
    source_url = "https://tradestat.commerce.gov.in/"
    data_category = DataCategory.AGGREGATE_TRADE_FLOW
    provides_contact_data = False
    supports_live_api = True
    license_name = "Ministry of Commerce & Industry, Govt. of India Open Statistical Data"
    terms_summary = (
        "HS-level import/export value and volume statistics. "
        "IEC/e-RCMC verification uses manual evidence review unless official DGFT API credentials are granted."
    )
    rate_limit_policy = RateLimitPolicy(
        requests_per_minute=10,
        requests_per_day=200,
        burst_limit=2,
        notes="Conservative rate cap for configured DGFT endpoint.",
    )

    def is_live_configured(self) -> bool:
        # TradeStat/API Setu access is onboarding/permission based.  Do not
        # pretend that a public /exim route exists without an operator-supplied
        # path and credentials.
        return bool(
            os.getenv("DGFT_API_BASE_URL", "").strip()
            and os.getenv("DGFT_API_KEY", "").strip()
            and os.getenv("DGFT_API_PATH", "").strip()
        )

    def _perform_live_fetch(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None,
        period_year: int,
    ) -> AdapterFetchResult:
        import httpx

        base_url = os.environ["DGFT_API_BASE_URL"].rstrip("/")
        api_key = os.environ["DGFT_API_KEY"]
        api_path = os.environ["DGFT_API_PATH"].strip().lstrip("/")
        try:
            resp = httpx.get(
                f"{base_url}/{api_path}",
                params={
                    "hs_code": hs_code,
                    "reporter": reporter_country,
                    "partner": partner_country or "",
                    "year": period_year,
                },
                headers={"X-API-Key": api_key},
                timeout=10.0,
            )
            resp.raise_for_status()
            payload = resp.json()
            records = payload.get("records", []) if isinstance(payload, dict) else []
            imported = self.import_manual_flows(records, dataset_id=f"dgft-live-{period_year}")
            imported.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            for flow in imported.flows:
                flow.provenance.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            return imported
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="error",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=f"DGFT live request failed safely: {type(exc).__name__}",
                errors=[type(exc).__name__],
            )


class UNComtradeAdapter(BaseTradeDataAdapter):
    """UN Comtrade API v1 adapter (global bilateral aggregate HS trade flows)."""

    source_id = DataSourceId.UN_COMTRADE
    source_name = "UN Comtrade Database"
    source_url = "https://comtradeplus.un.org/"
    data_category = DataCategory.AGGREGATE_TRADE_FLOW
    provides_contact_data = False
    supports_live_api = True
    license_name = "UN Comtrade Terms of Use (Public Data / API Subscription Key)"
    terms_summary = (
        "Official UN international merchandise trade aggregate data by HS code and country; "
        "never contains company-level leads."
    )
    rate_limit_policy = RateLimitPolicy(
        requests_per_minute=20,
        requests_per_day=500,
        burst_limit=5,
        notes="Respects UN Comtrade free/subscription API call caps.",
    )

    def is_live_configured(self) -> bool:
        return bool(os.getenv("UN_COMTRADE_SUBSCRIPTION_KEY", "").strip()) or (
            os.getenv("UN_COMTRADE_PUBLIC_PREVIEW_ENABLED", "").strip().lower() in {"1", "true", "yes"}
        )

    def _perform_live_fetch(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None,
        period_year: int,
    ) -> AdapterFetchResult:
        import httpx

        sub_key = os.getenv("UN_COMTRADE_SUBSCRIPTION_KEY", "").strip()
        if sub_key:
            base_url = os.getenv(
                "UN_COMTRADE_API_URL",
                "https://comtradeapi.un.org/data/v1/get/C/A/HS",
            ).rstrip("/")
            headers = {"Ocp-Apim-Subscription-Key": sub_key}
        else:
            base_url = os.getenv(
                "UN_COMTRADE_PREVIEW_URL",
                "https://comtradeapi.un.org/public/v1/preview/C/A/HS",
            ).rstrip("/")
            headers = {}
        try:
            params: dict[str, Any] = {
                "cmdCode": hs_code,
                "period": str(period_year),
                "reporterCode": _comtrade_country_code(reporter_country),
            }
            if partner_country:
                params["partnerCode"] = _comtrade_country_code(partner_country)
            resp = httpx.get(
                base_url,
                params=params,
                headers=headers,
                timeout=12.0,
            )
            resp.raise_for_status()
            payload = resp.json()
            raw_rows = payload.get("data", []) if isinstance(payload, dict) else []
            normalized = []
            for row in raw_rows:
                flow_code = str(row.get("flowCode", "X")).upper()
                trade_flow = "import" if flow_code in ("M", "IMPORT") else "export"
                normalized.append(
                    {
                        "commodity_name": row.get("cmdDesc") or f"HS {hs_code}",
                        "hs_code": str(row.get("cmdCode") or hs_code),
                        "reporter_country": str(row.get("reporterISO") or reporter_country),
                        "partner_country": str(row.get("partnerISO") or partner_country or "WLD"),
                        "trade_flow": trade_flow,
                        "period_year": int(row.get("period") or period_year),
                        "quantity": row.get("qty"),
                        "quantity_unit": row.get("qtyUnitAbbr"),
                        "value_usd": row.get("primaryValue"),
                    }
                )
            imported = self.import_manual_flows(normalized, dataset_id=f"uncomtrade-{period_year}")
            imported.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            for flow in imported.flows:
                flow.provenance.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            return imported
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="error",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=f"UN Comtrade live request failed safely: {type(exc).__name__}",
                errors=[type(exc).__name__],
            )


class FAOSTATAdapter(BaseTradeDataAdapter):
    """FAOSTAT food and agriculture trade/production statistics adapter."""

    source_id = DataSourceId.FAOSTAT
    source_name = "FAOSTAT (Food and Agriculture Organization)"
    source_url = "https://www.fao.org/faostat/"
    data_category = DataCategory.AGGREGATE_TRADE_FLOW
    provides_contact_data = False
    supports_live_api = True
    license_name = "CC BY-NC-SA 3.0 IGO (FAO Statistical Data License)"
    terms_summary = (
        "Aggregate country-level agricultural production and trade matrices; "
        "requires attribution and contains zero private company contacts."
    )
    rate_limit_policy = RateLimitPolicy(
        requests_per_minute=15,
        requests_per_day=300,
        burst_limit=3,
        notes="Conservative rate cap for FAOSTAT bulk/API pulls.",
    )

    def is_live_configured(self) -> bool:
        return os.getenv("FAOSTAT_LIVE_ENABLED", "").strip().lower() in {"1", "true", "yes"}

    def _perform_live_fetch(
        self,
        *,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None,
        period_year: int,
    ) -> AdapterFetchResult:
        import httpx

        base_url = os.getenv(
            "FAOSTAT_API_BASE_URL",
            "https://faostatservices.fao.org/api/v1/en",
        ).rstrip("/")
        domain = os.getenv("FAOSTAT_TRADE_DOMAIN", "TM").strip() or "TM"
        endpoint = base_url if "/data/" in base_url else f"{base_url}/data/{domain}"
        try:
            resp = httpx.get(
                endpoint,
                params={
                    "year": period_year,
                    "area": reporter_country,
                    "output_type": "json",
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            payload = resp.json()
            raw_rows = payload.get("data", []) if isinstance(payload, dict) else []
            normalized = []
            for row in raw_rows[:100]:
                normalized.append(
                    {
                        "commodity_name": row.get("Item") or f"HS {hs_code}",
                        "hs_code": hs_code,
                        "reporter_country": str(row.get("Reporter Countries") or reporter_country)[:64],
                        "partner_country": str(row.get("Partner Countries") or partner_country or "WLD")[:64],
                        "trade_flow": "import" if "import" in str(row.get("Element", "")).lower() else "export",
                        "period_year": int(row.get("Year") or period_year),
                        "quantity": row.get("Value"),
                        "quantity_unit": row.get("Unit"),
                    }
                )
            imported = self.import_manual_flows(normalized, dataset_id=f"faostat-{period_year}")
            imported.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            for flow in imported.flows:
                flow.provenance.mode = AdapterMode.LIVE_WHEN_CONFIGURED
            return imported
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return AdapterFetchResult(
                source_id=self.source_id,
                status="error",
                mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                message=f"FAOSTAT live request failed safely: {type(exc).__name__}",
                errors=[type(exc).__name__],
            )


class OptInDirectoryAdapter(BaseTradeDataAdapter):
    """Permitted/opt-in business contact directory adapter.

    Strictly rejects any contact lacking verifiable consent_basis, opt_in_verified=True,
    and opt_out_checked=True. Never fabricates or scrapes leads.
    """

    source_id = DataSourceId.OPT_IN_DIRECTORY
    source_name = "AGROVERSE Permitted & Opt-In Business Directory"
    source_url = "https://agroverse.local/permitted-directory"
    data_category = DataCategory.OPT_IN_CONTACT
    provides_contact_data = True
    supports_live_api = False
    license_name = "Explicit Opt-In & Applicable Data Protection Consent"
    terms_summary = (
        "Only verified opt-in business contacts and registered marketplace counterparties "
        "with documented consent basis and opt-out screening."
    )
    rate_limit_policy = RateLimitPolicy(
        requests_per_minute=30,
        requests_per_day=1000,
        burst_limit=10,
        notes="Internal validation and import rate cap.",
    )

    def is_live_configured(self) -> bool:
        return False

    def import_opt_in_contacts(
        self,
        records: list[dict[str, Any]],
        *,
        dataset_id: str | None = None,
        is_demo: bool = False,
    ) -> AdapterFetchResult:
        provenance = self.build_provenance(
            mode=AdapterMode.MANUAL_IMPORT,
            dataset_id=dataset_id or "opt-in-directory-import",
            is_demo=is_demo,
            notes="Permitted contacts only; unverified or opted-out contacts rejected.",
        )

        contacts: list[PermittedContactRecord] = []
        errors: list[str] = []
        rejected = 0

        for idx, raw in enumerate(records):
            try:
                if raw.get("opt_in_verified") is not True or raw.get("opt_out_checked") is not True:
                    raise ValueError("Contact must have opt_in_verified=True and opt_out_checked=True")
                consent_basis = str(raw.get("consent_basis") or "").strip()
                if len(consent_basis) < 4:
                    raise ValueError("Missing documented consent_basis")

                hs_codes = [normalize_hs_digits(str(code)) for code in raw.get("hs_codes", []) if str(code).strip()]
                for code in hs_codes:
                    validate_agricultural_item(hs_code=code)

                categories = [
                    validate_agricultural_item(category=cat)
                    for cat in raw.get("categories", [])
                    if str(cat).strip()
                ]
                if not hs_codes and not categories:
                    raise ValueError("Opt-in agricultural business contact must declare at least one agricultural HS code or category")

                record = PermittedContactRecord(
                    company_name=str(raw["company_name"]).strip(),
                    country=str(raw["country"]).strip().upper(),
                    city=raw.get("city"),
                    contact_channel=str(raw.get("contact_channel", "email")).strip().lower(),
                    contact_value=str(raw["contact_value"]).strip(),
                    consent_basis=consent_basis,
                    opt_in_verified=True,
                    opt_out_checked=True,
                    hs_codes=hs_codes,
                    categories=categories,
                    provenance=provenance,
                    is_demo=is_demo,
                )
                contacts.append(record)
            except (KeyError, TypeError, ValueError, NonAgriculturalGoodsError) as exc:
                rejected += 1
                errors.append(f"row[{idx}]: {exc}")

        status = "ok" if contacts else "rejected"
        return AdapterFetchResult(
            source_id=self.source_id,
            status=status,
            mode=AdapterMode.MANUAL_IMPORT,
            message=f"Imported {len(contacts)} permitted contact(s); rejected {rejected}.",
            contacts=contacts,
            rejected_count=rejected,
            errors=errors,
        )


class TradeDataAdapterRegistry:
    """Registry coordinating all authorized trade data adapters."""

    def __init__(self) -> None:
        self._adapters: dict[DataSourceId, BaseTradeDataAdapter] = {
            DataSourceId.APEDA: APEDAAdapter(),
            DataSourceId.DGFT: DGFTAdapter(),
            DataSourceId.UN_COMTRADE: UNComtradeAdapter(),
            DataSourceId.FAOSTAT: FAOSTATAdapter(),
            DataSourceId.OPT_IN_DIRECTORY: OptInDirectoryAdapter(),
        }
        self._stored_flows: list[AggregateTradeFlow] = []
        self._stored_contacts: list[PermittedContactRecord] = []

    def get(self, source_id: DataSourceId) -> BaseTradeDataAdapter:
        if source_id not in self._adapters:
            raise KeyError(f"Unknown data source adapter: {source_id}")
        return self._adapters[source_id]

    def list_statuses(self) -> list[AdapterStatus]:
        return [adapter.get_status() for adapter in self._adapters.values()]

    def import_flows(
        self,
        source_id: DataSourceId,
        records: list[dict[str, Any]],
        *,
        dataset_id: str | None = None,
        is_demo: bool = False,
    ) -> AdapterFetchResult:
        adapter = self.get(source_id)
        result = adapter.import_manual_flows(records, dataset_id=dataset_id, is_demo=is_demo)
        if result.flows:
            self._stored_flows.extend(result.flows)
        return result

    def import_contacts(
        self,
        records: list[dict[str, Any]],
        *,
        dataset_id: str | None = None,
        is_demo: bool = False,
    ) -> AdapterFetchResult:
        adapter = self.get(DataSourceId.OPT_IN_DIRECTORY)
        assert isinstance(adapter, OptInDirectoryAdapter)
        result = adapter.import_opt_in_contacts(records, dataset_id=dataset_id, is_demo=is_demo)
        if result.contacts:
            self._stored_contacts.extend(result.contacts)
        return result

    def fetch_live_flows(
        self,
        *,
        source_id: DataSourceId,
        hs_code: str,
        reporter_country: str,
        partner_country: str | None = None,
        period_year: int = 2025,
    ) -> AdapterFetchResult:
        adapter = self.get(source_id)
        result = adapter.fetch_live_flows(
            hs_code=hs_code,
            reporter_country=reporter_country,
            partner_country=partner_country,
            period_year=period_year,
        )
        if result.flows:
            self._stored_flows.extend(result.flows)
        return result

    def query_stored_flows(
        self,
        *,
        hs_code: str | None = None,
        reporter_country: str | None = None,
        partner_country: str | None = None,
        include_demo: bool = True,
    ) -> list[AggregateTradeFlow]:
        hs_prefix = normalize_hs_digits(hs_code) if hs_code else None
        rep = reporter_country.strip().upper() if reporter_country else None
        part = partner_country.strip().upper() if partner_country else None
        results: list[AggregateTradeFlow] = []
        for flow in self._stored_flows:
            if not include_demo and flow.provenance.is_demo:
                continue
            if hs_prefix and not flow.hs_code.startswith(hs_prefix):
                continue
            if rep and flow.reporter_country != rep:
                continue
            if part and flow.partner_country != part:
                continue
            results.append(flow)
        return results

    def list_permitted_contacts(self, *, include_demo: bool = True) -> list[PermittedContactRecord]:
        return [
            c for c in self._stored_contacts if include_demo or not c.is_demo
        ]
