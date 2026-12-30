"""Independent external provider adapters for global agricultural B2B company intelligence.

All adapters strictly obey:
- SSRF checks before every HTTP call (`validate_public_url`).
- Explicit `unavailable` state when credentials or endpoints are absent.
- No fabricated company records, emails, phone numbers, or trade stats.
- Clear license and source provenance (`EvidenceRef`) on every returned record.
"""

from __future__ import annotations

import json
import os
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import get_settings
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.services.market_workspace import COMTRADE_CODES
from app.services.registry_connectors import get_registry_connector

from .base import (
    BaseIntelProvider,
    CompanyCandidate,
    EvidenceRef,
    ProviderCapabilities,
    ProviderQueryResult,
    ProviderStatus,
    _utc_now_iso,
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b")
_MAILTO_RE = re.compile(r'mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24})', re.IGNORECASE)
_TEL_RE = re.compile(r'tel:([+\d][\d\s().-]{6,22})', re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{3,4}")
_HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
_IGNORED_EMAIL_DOMAINS = frozenset(
    {
        "example.com",
        "example.org",
        "example.net",
        "example.invalid",
        "host.com",
        "domain.com",
        "company.com",
        "yourdomain.com",
        "email.com",
        "sentry.io",
        "wixpress.com",
        "wix.com",
        "schema.org",
        "w3.org",
        "googleapis.com",
        "cloudflare.com",
        "gstatic.com",
        "wordpress.org",
        "shopify.com",
        "squarespace.com",
    }
)
_IGNORED_LOCAL_PREFIXES = ("noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "bounce", "postmaster")
_HEX_LOCAL_RE = re.compile(r"^[0-9a-f]{20,}$", re.IGNORECASE)
_IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|gif|webp|svg|ico|css|js)$", re.IGNORECASE)


def is_valid_public_email(email: str) -> bool:
    low = (email or "").strip().lower().removeprefix("mailto:")
    if "@" not in low or ".." in low or len(low) > 120:
        return False
    local, domain = low.split("@", 1)
    if not local or not domain or "." not in domain:
        return False
    if _IMAGE_EXT_RE.search(domain):
        return False
    if _HEX_LOCAL_RE.match(local):
        return False
    if local in {"example", "test", "user", "name", "email", "yourname", "placeholder"}:
        return False
    if any(local.startswith(pfx) for pfx in _IGNORED_LOCAL_PREFIXES):
        return False
    for blocked in _IGNORED_EMAIL_DOMAINS:
        if domain == blocked or domain.endswith("." + blocked):
            return False
    return True


def _env_or_setting(name: str, default: str = "") -> str:
    env_val = os.getenv(name)
    if env_val is not None:
        return env_val.strip()
    settings = get_settings()
    return str(getattr(settings, name, default) or default).strip()


# ---------------------------------------------------------------------------
# 1. GLEIF (Keyless, CC0-1.0)
# ---------------------------------------------------------------------------
class GleifProvider(BaseIntelProvider):
    provider_id = "gleif"
    name = "GLEIF Global LEI Index"
    keyless = True
    license_note = "CC0 1.0 Universal (public domain). Attribute GLEIF where appropriate."
    official_docs_url = "https://www.gleif.org/en/lei-data/gleif-api"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)
    min_request_interval_seconds = 0.25

    BASE_URL = "https://api.gleif.org/api/v1/lei-records"

    def _parse_record(self, item: dict[str, Any]) -> CompanyCandidate:
        attrs = item.get("attributes") or {}
        entity = attrs.get("entity") or {}
        legal_name = (entity.get("legalName") or {}).get("name") or item.get("id") or ""
        legal_addr = entity.get("legalAddress") or {}
        hq_addr = entity.get("headquartersAddress") or legal_addr
        addr_lines = [*(hq_addr.get("addressLines") or []), hq_addr.get("city"), hq_addr.get("country")]
        address = ", ".join(str(p).strip() for p in addr_lines if p) or None
        lei = str(item.get("id") or attrs.get("lei") or "").strip() or None
        reg_num = str(entity.get("registeredAs") or "").strip() or None
        country = str(legal_addr.get("country") or hq_addr.get("country") or "").strip().upper() or None
        status = str(entity.get("status") or "").strip() or None
        ev_url = f"https://search.gleif.org/#/record/{lei}" if lei else self.official_docs_url
        identifiers = {}
        if lei:
            identifiers["LEI"] = lei
        if reg_num:
            identifiers["REGISTRY_ID"] = reg_num
        return CompanyCandidate(
            name=str(legal_name).strip(),
            country=country,
            jurisdiction=str(entity.get("jurisdiction") or "").strip() or None,
            registration_number=reg_num,
            lei=lei,
            address=address,
            entity_status=status,
            role_hint="company",
            source_type="external",
            verification_state="verified" if status == "ACTIVE" else "unverified",
            confidence_score=90.0 if status == "ACTIVE" else 65.0,
            identifiers=identifiers,
            evidence=[
                EvidenceRef(
                    source_id=self.provider_id,
                    source_name=self.name,
                    url=ev_url,
                    retrieved_at=_utc_now_iso(),
                    license_note=self.license_note,
                    snippet=f"LEI={lei or 'n/a'} status={status or 'unknown'}",
                    state="verified" if status == "ACTIVE" else "unverified",
                )
            ],
        )

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        cleaned = (query or "").strip()
        if len(cleaned) < 2:
            return ProviderQueryResult(self.provider_id, "unverified", message="Query too short.")
        page_size = max(1, min(limit, 25))
        params: dict[str, Any] = {"filter[fulltext]": cleaned, "page[size]": page_size}
        if country and len(country.strip()) == 2:
            params["filter[entity.legalAddress.country]"] = country.strip().upper()

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(
                    self.BASE_URL,
                    params=params,
                    headers={"Accept": "application/vnd.api+json"},
                    client=client,
                )
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"GLEIF returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                rows = resp.json().get("data") or []
                candidates = [self._parse_record(r) for r in rows if isinstance(r, dict)]
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if candidates else "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} GLEIF record(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"GLEIF lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("search", params, _fetch)

    def verify_company(
        self,
        *,
        name: str | None = None,
        identifier: str | None = None,
        identifier_type: str | None = None,
        country: str | None = None,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        if identifier and (identifier_type or "").upper() == "LEI":
            lei = identifier.strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{20}", lei):
                return ProviderQueryResult(self.provider_id, "unverified", message="Invalid LEI format (expected 20 chars).")

            def _fetch_lei() -> ProviderQueryResult:
                try:
                    resp = self._http_get(
                        f"{self.BASE_URL}/{lei}",
                        headers={"Accept": "application/vnd.api+json"},
                        client=client,
                    )
                    if resp.status_code == 404:
                        return ProviderQueryResult(
                            self.provider_id, "unverified", message="LEI not found in GLEIF.", http_status=404
                        )
                    if resp.status_code != 200:
                        return ProviderQueryResult(
                            self.provider_id,
                            "unavailable",
                            message=f"GLEIF returned HTTP {resp.status_code}.",
                            http_status=resp.status_code,
                        )
                    data = resp.json().get("data")
                    cand = self._parse_record(data) if isinstance(data, dict) else None
                    return ProviderQueryResult(
                        self.provider_id,
                        cand.verification_state if cand else "unverified",
                        candidates=[cand] if cand else [],
                        evidence=list(cand.evidence) if cand else [],
                        message="GLEI record verified." if cand else "No record returned.",
                        http_status=200,
                    )
                except Exception as exc:
                    return ProviderQueryResult(
                        self.provider_id, "unavailable", message=f"GLEIF LEI check failed: {type(exc).__name__}"
                    )

            return self._run_cached("verify_lei", {"lei": lei}, _fetch_lei)
        if name:
            return self.search_companies(name, country=country, limit=5, client=client)
        return ProviderQueryResult(self.provider_id, "unverified", message="Provide LEI or company name.")


# ---------------------------------------------------------------------------
# 2. SEC EDGAR (Keyless, requires descriptive User-Agent)
# ---------------------------------------------------------------------------
class SecEdgarProvider(BaseIntelProvider):
    provider_id = "sec_edgar"
    name = "SEC EDGAR Public Filings"
    keyless = True
    license_note = "U.S. public domain (SEC.gov). Fair-access policy requires descriptive User-Agent (<=10 req/s)."
    official_docs_url = "https://www.sec.gov/search-filings/edgar-application-programming-interfaces"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)
    min_request_interval_seconds = 0.2

    SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
    SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

    def _headers(self) -> dict[str, str]:
        ua = _env_or_setting("SEC_EDGAR_USER_AGENT", "AGROVERSE-AI/2.5 (contact@agroverse.example)")
        return {"User-Agent": ua, "Accept": "application/json"}

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        cleaned = (query or "").strip()
        if len(cleaned) < 2:
            return ProviderQueryResult(self.provider_id, "unverified", message="Query too short.")
        params = {"q": f'"{cleaned}"', "forms": "10-K,20-F"}

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(self.SEARCH_URL, params=params, headers=self._headers(), client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"SEC EDGAR returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                hits = ((resp.json().get("hits") or {}).get("hits") or [])[: max(1, min(limit, 20))]
                seen_ciks: set[str] = set()
                candidates: list[CompanyCandidate] = []
                for hit in hits:
                    src = hit.get("_source") or {}
                    display_names = src.get("display_names") or []
                    name = str(display_names[0] if display_names else "").strip()
                    ciks = src.get("ciks") or []
                    cik = str(ciks[0]).zfill(10) if ciks else ""
                    if not name or (cik and cik in seen_ciks):
                        continue
                    if cik:
                        seen_ciks.add(cik)
                    ev_url = (
                        f"https://www.sec.gov/edgar/browse/?CIK={cik}" if cik else self.official_docs_url
                    )
                    candidates.append(
                        CompanyCandidate(
                            name=name,
                            country="US",
                            cik=cik or None,
                            entity_status="FILER",
                            role_hint="company",
                            verification_state="verified",
                            confidence_score=80.0,
                            identifiers={"CIK": cik} if cik else {},
                            evidence=[
                                EvidenceRef(
                                    source_id=self.provider_id,
                                    source_name=self.name,
                                    url=ev_url,
                                    retrieved_at=_utc_now_iso(),
                                    license_note=self.license_note,
                                    snippet=f"Form {src.get('form', '10-K')} filed {src.get('file_date', '')}",
                                    state="verified",
                                )
                            ],
                        )
                    )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if candidates else "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} SEC EDGAR filer(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"SEC EDGAR search failed: {type(exc).__name__}"
                )

        return self._run_cached("search", {"q": cleaned, "limit": limit}, _fetch)

    def verify_company(
        self,
        *,
        name: str | None = None,
        identifier: str | None = None,
        identifier_type: str | None = None,
        country: str | None = None,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        if identifier and (identifier_type or "").upper() == "CIK":
            digits = re.sub(r"\D", "", identifier)
            if not digits or len(digits) > 10:
                return ProviderQueryResult(self.provider_id, "unverified", message="Invalid CIK format.")
            cik = digits.zfill(10)

            def _fetch_cik() -> ProviderQueryResult:
                try:
                    resp = self._http_get(
                        self.SUBMISSIONS_URL.format(cik=cik), headers=self._headers(), client=client
                    )
                    if resp.status_code == 404:
                        return ProviderQueryResult(
                            self.provider_id, "unverified", message="CIK not found in SEC EDGAR.", http_status=404
                        )
                    if resp.status_code != 200:
                        return ProviderQueryResult(
                            self.provider_id,
                            "unavailable",
                            message=f"SEC EDGAR returned HTTP {resp.status_code}.",
                            http_status=resp.status_code,
                        )
                    body = resp.json()
                    entity_name = str(body.get("name") or "").strip()
                    addr = ((body.get("addresses") or {}).get("business") or {})
                    addr_str = ", ".join(
                        str(addr.get(k) or "").strip()
                        for k in ("street1", "city", "stateOrCountry", "zipCode")
                        if addr.get(k)
                    ) or None
                    ev = EvidenceRef(
                        source_id=self.provider_id,
                        source_name=self.name,
                        url=f"https://www.sec.gov/edgar/browse/?CIK={cik}",
                        retrieved_at=_utc_now_iso(),
                        license_note=self.license_note,
                        snippet=f"SIC={body.get('sic', '')} ({body.get('sicDescription', '')})",
                        state="verified",
                    )
                    cand = CompanyCandidate(
                        name=entity_name or f"CIK {cik}",
                        country="US",
                        cik=cik,
                        website=str(body.get("website") or "").strip() or None,
                        address=addr_str,
                        entity_status="ACTIVE_FILER",
                        verification_state="verified",
                        confidence_score=90.0,
                        identifiers={"CIK": cik},
                        evidence=[ev],
                        raw_summary={"sic": body.get("sic"), "sic_description": body.get("sicDescription")},
                    )
                    return ProviderQueryResult(
                        self.provider_id,
                        "verified",
                        candidates=[cand],
                        evidence=[ev],
                        message="SEC EDGAR CIK verified.",
                        http_status=200,
                    )
                except Exception as exc:
                    return ProviderQueryResult(
                        self.provider_id, "unavailable", message=f"SEC EDGAR CIK check failed: {type(exc).__name__}"
                    )

            return self._run_cached("verify_cik", {"cik": cik}, _fetch_cik)
        if name:
            return self.search_companies(name, country=country, limit=5, client=client)
        return ProviderQueryResult(self.provider_id, "unverified", message="Provide CIK or company name.")


# ---------------------------------------------------------------------------
# 3. UN Comtrade (Public preview keyless, full subscription keyed)
# ---------------------------------------------------------------------------
class UnComtradeProvider(BaseIntelProvider):
    provider_id = "un_comtrade"
    name = "UN Comtrade"
    keyless = True
    license_note = "Check UN Comtrade terms for redistribution; preview endpoint is rate-limited."
    official_docs_url = "https://comtradeplus.un.org/"
    capabilities = ProviderCapabilities(trade_stats=True)
    min_request_interval_seconds = 1.0

    PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
    FULL_URL = "https://comtradeapi.un.org/data/v1/get/C/A/HS"

    def _sub_key(self) -> str:
        return _env_or_setting("UN_COMTRADE_SUBSCRIPTION_KEY") or _env_or_setting("UN_COMTRADE_API_KEY")

    def get_status(self) -> ProviderStatus:
        has_key = bool(self._sub_key())
        preview_on = _env_or_setting("UN_COMTRADE_PUBLIC_PREVIEW_ENABLED", "false").lower() in {"1", "true", "yes"}
        live = self.is_live_enabled()
        if not live:
            status, reason = "unavailable", "Outbound company intelligence requests are disabled."
        elif has_key:
            status, reason = "available", "Subscription API key configured."
        elif preview_on:
            status, reason = "preview", "Public preview endpoint enabled (rate-limited, no key)."
        else:
            status, reason = "unavailable", "Set UN_COMTRADE_SUBSCRIPTION_KEY or UN_COMTRADE_PUBLIC_PREVIEW_ENABLED=true."
        return ProviderStatus(
            provider_id=self.provider_id,
            name=self.name,
            status=status,  # type: ignore[arg-type]
            configured=has_key or preview_on,
            keyless=not has_key,
            license_note=self.license_note,
            official_docs_url=self.official_docs_url,
            reason=reason,
            capabilities=self.capabilities,
            checked_at=_utc_now_iso(),
        )

    def get_trade_stats(
        self,
        *,
        hs_code: str,
        reporter: str,
        partner: str,
        period: str,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        status_info = self.get_status()
        if status_info.status == "unavailable":
            return ProviderQueryResult(self.provider_id, "unavailable", message=status_info.reason)
        hs = re.sub(r"\D", "", hs_code or "")
        rep_code = COMTRADE_CODES.get(reporter.upper()) if len(reporter) == 2 else reporter
        par_code = COMTRADE_CODES.get(partner.upper()) if len(partner) == 2 else partner
        if not hs or not rep_code or not par_code:
            return ProviderQueryResult(
                self.provider_id, "unverified", message="Provide valid HS code and ISO-2/M49 reporter & partner codes."
            )
        sub_key = self._sub_key()
        url = self.FULL_URL if sub_key else self.PREVIEW_URL
        params = {
            "reporterCode": str(rep_code),
            "partnerCode": str(par_code),
            "cmdCode": hs[:6],
            "period": period,
            "maxRecords": 25,
        }
        headers = {"Ocp-Apim-Subscription-Key": sub_key} if sub_key else {}

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(url, params=params, headers=headers, client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"UN Comtrade returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                rows = (resp.json().get("data") or [])[:25]
                ev = EvidenceRef(
                    source_id=self.provider_id,
                    source_name=self.name,
                    url=f"https://comtradeplus.un.org/TradeFlow?hs={hs[:6]}",
                    retrieved_at=_utc_now_iso(),
                    license_note=self.license_note,
                    snippet=f"Rows={len(rows)} mode={'subscription' if sub_key else 'preview'}",
                    state="verified" if sub_key else "estimated",
                )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if (sub_key and rows) else ("estimated" if rows else "unverified"),
                    trade_rows=rows,
                    evidence=[ev],
                    message=f"Retrieved {len(rows)} UN Comtrade row(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"UN Comtrade request failed: {type(exc).__name__}"
                )

        return self._run_cached("trade", params, _fetch)


# ---------------------------------------------------------------------------
# 4. Companies House UK (Credential-gated)
# ---------------------------------------------------------------------------
class CompaniesHouseProvider(BaseIntelProvider):
    provider_id = "companies_house"
    name = "UK Companies House"
    keyless = False
    license_note = "Open Government Licence v3.0 (UK Companies House)."
    official_docs_url = "https://developer.company-information.service.gov.uk/"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)

    BASE_URL = "https://api.company-information.service.gov.uk"

    def _api_key(self) -> str:
        return _env_or_setting("COMPANIES_HOUSE_API_KEY") or _env_or_setting("UK_COMPANIES_HOUSE_API_KEY")

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        api_key = self._api_key()
        if not api_key:
            return ProviderQueryResult(
                self.provider_id,
                "unavailable",
                message="COMPANIES_HOUSE_API_KEY is not configured.",
            )
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        params = {"q": query.strip(), "items_per_page": max(1, min(limit, 20))}

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(
                    f"{self.BASE_URL}/search/companies",
                    params=params,
                    auth=(api_key, ""),
                    client=client,
                )
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"Companies House returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                items = resp.json().get("items") or []
                candidates: list[CompanyCandidate] = []
                for it in items:
                    num = str(it.get("company_number") or "").strip() or None
                    ev_url = (
                        f"https://find-and-update.company-information.service.gov.uk/company/{num}"
                        if num
                        else self.official_docs_url
                    )
                    candidates.append(
                        CompanyCandidate(
                            name=str(it.get("title") or "").strip(),
                            country="GB",
                            jurisdiction="gb",
                            registration_number=num,
                            address=str(it.get("address_snippet") or "").strip() or None,
                            entity_status=str(it.get("company_status") or "").strip() or None,
                            verification_state="verified" if it.get("company_status") == "active" else "unverified",
                            confidence_score=88.0 if it.get("company_status") == "active" else 60.0,
                            identifiers={"UK_COMPANY_NUMBER": num} if num else {},
                            evidence=[
                                EvidenceRef(
                                    source_id=self.provider_id,
                                    source_name=self.name,
                                    url=ev_url,
                                    retrieved_at=_utc_now_iso(),
                                    license_note=self.license_note,
                                    snippet=f"status={it.get('company_status', 'unknown')}",
                                    state="verified" if it.get("company_status") == "active" else "unverified",
                                )
                            ],
                        )
                    )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if candidates else "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} UK Companies House record(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"Companies House lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("search", params, _fetch)


# ---------------------------------------------------------------------------
# 5. OpenCorporates (Credential-gated; licensing notice)
# ---------------------------------------------------------------------------
class OpenCorporatesProvider(BaseIntelProvider):
    provider_id = "opencorporates"
    name = "OpenCorporates"
    keyless = False
    license_note = "ODbL / commercial license required for production/bulk use; requires OPENCORPORATES_API_KEY."
    official_docs_url = "https://api.opencorporates.com/documentation/API-Reference"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)

    BASE_URL = "https://api.opencorporates.com/v0.4/companies/search"

    def _api_key(self) -> str:
        return _env_or_setting("OPENCORPORATES_API_KEY")

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        api_key = self._api_key()
        if not api_key:
            return ProviderQueryResult(
                self.provider_id,
                "unavailable",
                message="OPENCORPORATES_API_KEY is not configured.",
            )
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        params: dict[str, Any] = {
            "q": query.strip(),
            "api_token": api_key,
            "per_page": max(1, min(limit, 20)),
        }
        if country and len(country.strip()) == 2:
            params["jurisdiction_code"] = country.strip().lower()

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(self.BASE_URL, params=params, client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"OpenCorporates returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                companies = ((resp.json().get("results") or {}).get("companies") or [])
                candidates: list[CompanyCandidate] = []
                for entry in companies:
                    c = (entry.get("company") or {}) if isinstance(entry, dict) else {}
                    name = str(c.get("name") or "").strip()
                    if not name:
                        continue
                    num = str(c.get("company_number") or "").strip() or None
                    jurisdiction = str(c.get("jurisdiction_code") or "").strip() or None
                    ev_url = str(c.get("opencorporates_url") or self.official_docs_url)
                    candidates.append(
                        CompanyCandidate(
                            name=name,
                            country=jurisdiction[:2].upper() if jurisdiction else None,
                            jurisdiction=jurisdiction,
                            registration_number=num,
                            entity_status=str(c.get("current_status") or "").strip() or None,
                            verification_state="verified",
                            confidence_score=80.0,
                            identifiers={"OC_COMPANY_NUMBER": num} if num else {},
                            evidence=[
                                EvidenceRef(
                                    source_id=self.provider_id,
                                    source_name=self.name,
                                    url=ev_url,
                                    retrieved_at=_utc_now_iso(),
                                    license_note=self.license_note,
                                    snippet=f"jurisdiction={jurisdiction or 'unknown'}",
                                    state="verified",
                                )
                            ],
                        )
                    )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if candidates else "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} OpenCorporates record(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"OpenCorporates lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("search", {"q": query.strip(), "country": country, "limit": limit}, _fetch)


# ---------------------------------------------------------------------------
# 6. MCA Open Company Data — India via OGD data.gov.in (Credential-gated)
# ---------------------------------------------------------------------------
class McaIndiaProvider(BaseIntelProvider):
    provider_id = "mca_india"
    name = "MCA Open Company Data (India / data.gov.in)"
    keyless = False
    license_note = "Government Open Data License - India (GODL-India)."
    official_docs_url = "https://www.data.gov.in/"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)

    def _config(self) -> tuple[str, str]:
        return _env_or_setting("DATA_GOV_IN_API_KEY"), _env_or_setting("MCA_API_RESOURCE_ID")

    def is_configured(self) -> bool:
        key, res = self._config()
        return bool(key and res)

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        api_key, resource_id = self._config()
        if not (api_key and resource_id):
            return ProviderQueryResult(
                self.provider_id,
                "unavailable",
                message="DATA_GOV_IN_API_KEY and MCA_API_RESOURCE_ID are not configured.",
            )
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        url = f"https://api.data.gov.in/resource/{resource_id}"
        params = {
            "api-key": api_key,
            "format": "json",
            "limit": max(1, min(limit, 20)),
            "filters[CompanyName]": query.strip(),
        }

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(url, params=params, client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"MCA/OGD returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                records = resp.json().get("records") or []
                candidates: list[CompanyCandidate] = []
                for rec in records:
                    name = str(rec.get("CompanyName") or rec.get("company_name") or "").strip()
                    if not name:
                        continue
                    cin = str(rec.get("CIN") or rec.get("cin") or "").strip() or None
                    candidates.append(
                        CompanyCandidate(
                            name=name,
                            country="IN",
                            jurisdiction="in",
                            registration_number=cin,
                            address=str(rec.get("Registered_Office_Address") or "").strip() or None,
                            entity_status=str(rec.get("CompanyStatus") or "").strip() or None,
                            verification_state="verified",
                            confidence_score=85.0,
                            identifiers={"CIN": cin} if cin else {},
                            evidence=[
                                EvidenceRef(
                                    source_id=self.provider_id,
                                    source_name=self.name,
                                    url=f"https://www.data.gov.in/resource/{resource_id}",
                                    retrieved_at=_utc_now_iso(),
                                    license_note=self.license_note,
                                    snippet=f"CIN={cin or 'n/a'}",
                                    state="verified",
                                )
                            ],
                        )
                    )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if candidates else "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} MCA record(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"MCA lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("search", {"q": query.strip(), "limit": limit}, _fetch)


# ---------------------------------------------------------------------------
# 7. APEDA / DGFT IEC / GSTIN Adapter (wraps existing registry_connectors.py)
# ---------------------------------------------------------------------------
class ApedaRegistryAdapter(BaseIntelProvider):
    provider_id = "apeda_dgft_gstin"
    name = "APEDA e-RCMC / DGFT IEC / GSTIN Connectors"
    keyless = False
    license_note = "Authorized Indian government/partner registry APIs (existing registry_connectors.py)."
    official_docs_url = "https://www.apeda.gov.in/"
    capabilities = ProviderCapabilities(company_verify=True)

    _TYPE_MAP = {
        "APEDA": "APEDA_ERCMC",
        "APEDA_ERCMC": "APEDA_ERCMC",
        "IEC": "IEC_DGFT",
        "IEC_DGFT": "IEC_DGFT",
        "GSTIN": "GSTIN",
    }

    def is_configured(self) -> bool:
        return any(
            get_registry_connector(t).is_configured()
            for t in ("APEDA_ERCMC", "IEC_DGFT", "GSTIN")
        )

    def verify_company(
        self,
        *,
        name: str | None = None,
        identifier: str | None = None,
        identifier_type: str | None = None,
        country: str | None = None,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        if not identifier:
            return ProviderQueryResult(self.provider_id, "unverified", message="Provide IEC, GSTIN, or APEDA e-RCMC number.")
        vtype = self._TYPE_MAP.get((identifier_type or "APEDA_ERCMC").upper(), "APEDA_ERCMC")
        connector = get_registry_connector(vtype)
        outcome = connector.lookup(identifier_value=identifier, company_name=name or "")
        ev = EvidenceRef(
            source_id=self.provider_id,
            source_name=connector.label,
            url=outcome.official_portal_url,
            retrieved_at=outcome.checked_at.isoformat(),
            license_note=self.license_note,
            snippet=outcome.message,
            state=outcome.status if outcome.status in {"verified", "unverified", "unavailable"} else "unavailable",  # type: ignore[arg-type]
        )
        return ProviderQueryResult(
            self.provider_id,
            ev.state,
            evidence=[ev],
            message=outcome.message,
        )


# ---------------------------------------------------------------------------
# 8. Public Website Metadata & JSON-LD Extractor (SSRF + robots.txt guarded)
# ---------------------------------------------------------------------------
class _MetaAndJsonLdParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title: str = ""
        self._in_title = False
        self._in_ld = False
        self._ld_buf: list[str] = []
        self.json_ld: list[Any] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "title":
            self._in_title = True
        elif t == "script" and "ld+json" in attr_map.get("type", "").lower():
            self._in_ld = True
            self._ld_buf = []
        elif t == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").lower().strip()
            val = attr_map.get("content", "").strip()
            if key and val:
                self.meta[key] = val[:400]

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "script" and self._in_ld:
            self._in_ld = False
            raw = "".join(self._ld_buf).strip()
            if raw:
                try:
                    self.json_ld.append(json.loads(raw))
                except ValueError:
                    pass

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_ld:
            self._ld_buf.append(data)


def _robots_allowed(url: str, *, client: httpx.Client | None = None, timeout: float = 4.0) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        validate_public_url(robots_url)
        if client is not None:
            resp = client.get(robots_url, headers={"User-Agent": "AGROVERSE-AI-Bot/1.0"}, timeout=timeout)
        else:
            with httpx.Client(follow_redirects=False, timeout=timeout) as own:
                resp = own.get(robots_url, headers={"User-Agent": "AGROVERSE-AI-Bot/1.0"})
        if resp.status_code != 200:
            return True
        rp = RobotFileParser()
        rp.parse(resp.text.splitlines())
        return rp.can_fetch("AGROVERSE-AI-Bot", url)
    except Exception:
        return False


class PublicWebsiteMetaProvider(BaseIntelProvider):
    provider_id = "public_website"
    name = "Public Website Metadata (JSON-LD / OpenGraph)"
    keyless = True
    license_note = "Extracts only publicly published metadata where robots.txt permits; never guesses contacts."
    official_docs_url = "https://schema.org/Organization"
    capabilities = ProviderCapabilities(public_contacts=True)
    min_request_interval_seconds = 1.0

    def discover_public_contacts(
        self, *, website_url: str, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        try:
            target = validate_public_url(website_url)
        except SSRFBlockedError as exc:
            return ProviderQueryResult(self.provider_id, "unavailable", message=f"Blocked URL: {exc}")

        if not _robots_allowed(target.url, client=client):
            return ProviderQueryResult(
                self.provider_id,
                "unavailable",
                message="robots.txt disallows automated access or could not be verified.",
            )

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(
                    target.url,
                    headers={"Accept": "text/html,application/xhtml+xml", "User-Agent": "AGROVERSE-AI-Bot/1.0"},
                    client=client,
                )
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"Website returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                def _extract_from_html(page_html: str) -> tuple[str, list[str], list[str]]:
                    p = _MetaAndJsonLdParser()
                    p.feed(page_html)
                    found_emails: set[str] = set()
                    found_phones: set[str] = set()
                    name_val = p.meta.get("og:site_name") or p.title.strip()[:200] or target.host
                    for block in p.json_ld:
                        items = block if isinstance(block, list) else [block]
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            if item.get("name") and str(item.get("@type", "")).lower() in {"organization", "corporation", "localbusiness"}:
                                name_val = str(item["name"]).strip()[:200]
                            if isinstance(item.get("email"), str):
                                em = item["email"].removeprefix("mailto:").strip().lower()
                                if is_valid_public_email(em):
                                    found_emails.add(em)
                            if isinstance(item.get("telephone"), str):
                                ph = item["telephone"].strip()[:40]
                                if sum(ch.isdigit() for ch in ph) >= 7:
                                    found_phones.add(ph)
                    for m in _MAILTO_RE.findall(page_html):
                        em = m.strip().lower()
                        if is_valid_public_email(em):
                            found_emails.add(em)
                    for m in _EMAIL_RE.findall(page_html):
                        em = m.strip().lower()
                        if is_valid_public_email(em):
                            found_emails.add(em)
                        if len(found_emails) >= 10:
                            break
                    for m in _TEL_RE.findall(page_html):
                        ph = m.strip()[:40]
                        if sum(ch.isdigit() for ch in ph) >= 7:
                            found_phones.add(ph)
                        if len(found_phones) >= 6:
                            break
                    if not found_phones:
                        for m in _PHONE_RE.findall(p.meta.get("description", "")):
                            cleaned = m.strip()
                            if sum(ch.isdigit() for ch in cleaned) >= 8:
                                found_phones.add(cleaned)
                            if len(found_phones) >= 4:
                                break
                    return name_val, sorted(found_emails)[:10], sorted(found_phones)[:6]

                html = resp.text[:512_000]
                org_name, home_emails, home_phones = _extract_from_html(html)
                emails: set[str] = set(home_emails)
                phones: set[str] = set(home_phones)
                pages_checked = [target.url]

                # Follow up to 2 same-origin Contact / About links if contact info is sparse
                if (not emails or not phones) and len(html) > 0:
                    from urllib.parse import urljoin, urlsplit

                    base_host = (urlsplit(target.url).hostname or "").lower().removeprefix("www.")
                    sub_links: list[str] = []
                    for raw_href in _HREF_RE.findall(html):
                        hl = raw_href.lower()
                        if not any(k in hl for k in ("contact", "about", "reach", "enquiry", "inquiry")):
                            continue
                        if raw_href.startswith(("mailto:", "tel:", "javascript:", "#")):
                            continue
                        full_sub = urljoin(target.url, raw_href)
                        sp = urlsplit(full_sub)
                        if sp.scheme not in {"http", "https"}:
                            continue
                        sub_host = (sp.hostname or "").lower().removeprefix("www.")
                        if sub_host != base_host or full_sub in pages_checked or full_sub in sub_links:
                            continue
                        sub_links.append(full_sub)
                        if len(sub_links) >= 2:
                            break

                    for sub_url in sub_links:
                        try:
                            if not _robots_allowed(sub_url, client=client):
                                continue
                            sub_resp = self._http_get(
                                sub_url,
                                headers={"Accept": "text/html,application/xhtml+xml", "User-Agent": "AGROVERSE-AI-Bot/1.0"},
                                client=client,
                            )
                            if sub_resp.status_code == 200:
                                pages_checked.append(sub_url)
                                _, s_emails, s_phones = _extract_from_html(sub_resp.text[:512_000])
                                emails.update(s_emails)
                                phones.update(s_phones)
                        except Exception:
                            continue

                ev = EvidenceRef(
                    source_id=self.provider_id,
                    source_name=self.name,
                    url=pages_checked[-1],
                    retrieved_at=_utc_now_iso(),
                    license_note=self.license_note,
                    snippet=f"Extracted {len(emails)} public email(s) and {len(phones)} phone(s) across {len(pages_checked)} page(s).",
                    state="unverified",
                )
                cand = CompanyCandidate(
                    name=org_name,
                    website=target.url,
                    role_hint="company",
                    verification_state="unverified",
                    confidence_score=55.0 if (emails or phones) else 30.0,
                    public_emails=sorted(emails)[:10],
                    public_phones=sorted(phones)[:6],
                    evidence=[ev],
                )
                return ProviderQueryResult(
                    self.provider_id,
                    "unverified",
                    candidates=[cand],
                    evidence=[ev],
                    message="Public metadata extracted (unverified until registry match).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"Website metadata fetch failed: {type(exc).__name__}"
                )

        return self._run_cached("contacts", {"url": target.url}, _fetch)


# ---------------------------------------------------------------------------
# 9. Wikidata Entity Resolution (Keyless, CC0-1.0)
# ---------------------------------------------------------------------------
class WikidataProvider(BaseIntelProvider):
    provider_id = "wikidata"
    name = "Wikidata Public Knowledge Graph"
    keyless = True
    license_note = "CC0 1.0 Universal (Wikidata structured data)."
    official_docs_url = "https://www.wikidata.org/w/api.php"
    capabilities = ProviderCapabilities(company_search=True, company_verify=True)
    min_request_interval_seconds = 0.5

    API_URL = "https://www.wikidata.org/w/api.php"

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": _env_or_setting("SEC_EDGAR_USER_AGENT", "AGROVERSE-AI/2.5 (contact@agroverse.example)"),
            "Accept": "application/json",
        }

    def search_companies(
        self, query: str, *, country: str | None = None, limit: int = 10, client: httpx.Client | None = None
    ) -> ProviderQueryResult:
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        cleaned = (query or "").strip()
        if len(cleaned) < 2:
            return ProviderQueryResult(self.provider_id, "unverified", message="Query too short.")
        page_size = max(1, min(limit, 10))
        params = {
            "action": "wbsearchentities",
            "search": cleaned,
            "language": "en",
            "format": "json",
            "limit": page_size,
        }

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(self.API_URL, params=params, headers=self._headers(), client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"Wikidata returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                hits = resp.json().get("search") or []
                qids = [str(h.get("id")) for h in hits if h.get("id")]
                entities_map: dict[str, Any] = {}
                if qids:
                    det = self._http_get(
                        self.API_URL,
                        params={
                            "action": "wbgetentities",
                            "ids": "|".join(qids[:10]),
                            "props": "claims|descriptions|labels",
                            "languages": "en",
                            "format": "json",
                        },
                        headers=self._headers(),
                        client=client,
                    )
                    if det.status_code == 200:
                        entities_map = det.json().get("entities") or {}

                candidates: list[CompanyCandidate] = []
                for h in hits:
                    qid = str(h.get("id") or "").strip()
                    label = str(h.get("label") or qid).strip()
                    desc = str(h.get("description") or "").strip()
                    entity = entities_map.get(qid) or {}
                    claims = entity.get("claims") or {}
                    website = None
                    p856 = claims.get("P856") or []
                    if p856:
                        val = ((p856[0].get("mainsnak") or {}).get("datavalue") or {}).get("value")
                        if isinstance(val, str) and val.startswith(("http://", "https://")):
                            website = val
                    lei = None
                    p1278 = claims.get("P1278") or []
                    if p1278:
                        val = ((p1278[0].get("mainsnak") or {}).get("datavalue") or {}).get("value")
                        if isinstance(val, str):
                            lei = val.strip().upper()
                    ev_url = f"https://www.wikidata.org/wiki/{qid}" if qid else self.official_docs_url
                    candidates.append(
                        CompanyCandidate(
                            name=label,
                            country=country.upper() if country and len(country) == 2 else None,
                            lei=lei,
                            website=website,
                            role_hint="company",
                            verification_state="unverified",
                            confidence_score=55.0 if website or lei else 35.0,
                            identifiers={**({"WIKIDATA_QID": qid} if qid else {}), **({"LEI": lei} if lei else {})},
                            evidence=[
                                EvidenceRef(
                                    source_id=self.provider_id,
                                    source_name=self.name,
                                    url=ev_url,
                                    retrieved_at=_utc_now_iso(),
                                    license_note=self.license_note,
                                    snippet=desc[:220] or f"Wikidata entity {qid}",
                                    state="unverified",
                                )
                            ],
                        )
                    )
                return ProviderQueryResult(
                    self.provider_id,
                    "unverified",
                    candidates=candidates,
                    message=f"Found {len(candidates)} Wikidata entity match(es).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"Wikidata lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("search", {"q": cleaned, "limit": page_size}, _fetch)


# ---------------------------------------------------------------------------
# 10. World Bank Food/Agri Macro Trade Indicators (Keyless, CC BY 4.0)
# ---------------------------------------------------------------------------
class WorldBankTradeProvider(BaseIntelProvider):
    provider_id = "world_bank"
    name = "World Bank Indicators API v2"
    keyless = True
    license_note = "CC BY 4.0 (World Bank Open Data)."
    official_docs_url = "https://datahelpdesk.worldbank.org/knowledgebase/articles/889392"
    capabilities = ProviderCapabilities(trade_stats=True)
    min_request_interval_seconds = 0.25

    BASE_URL = "https://api.worldbank.org/v2"

    def get_macro_indicator(
        self,
        *,
        country_code: str = "IND",
        indicator: str = "TM.VAL.FOOD.ZS.UN",
        per_page: int = 5,
        client: httpx.Client | None = None,
    ) -> ProviderQueryResult:
        if not self.is_live_enabled():
            return ProviderQueryResult(self.provider_id, "unavailable", message="Live intel requests disabled.")
        cc = re.sub(r"[^A-Za-z0-9]", "", country_code or "IND").upper()
        ind = re.sub(r"[^A-Za-z0-9._]", "", indicator or "TM.VAL.FOOD.ZS.UN").upper()
        url = f"{self.BASE_URL}/country/{cc}/indicator/{ind}"
        params = {"format": "json", "per_page": max(1, min(per_page, 20))}

        def _fetch() -> ProviderQueryResult:
            try:
                resp = self._http_get(url, params=params, client=client)
                if resp.status_code != 200:
                    return ProviderQueryResult(
                        self.provider_id,
                        "unavailable",
                        message=f"World Bank returned HTTP {resp.status_code}.",
                        http_status=resp.status_code,
                    )
                payload = resp.json()
                rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and isinstance(payload[1], list) else []
                clean_rows = [
                    {
                        "country": (r.get("country") or {}).get("value"),
                        "country_iso3": r.get("countryiso3code"),
                        "indicator": (r.get("indicator") or {}).get("id"),
                        "indicator_name": (r.get("indicator") or {}).get("value"),
                        "year": r.get("date"),
                        "value": r.get("value"),
                    }
                    for r in rows
                    if isinstance(r, dict)
                ]
                ev = EvidenceRef(
                    source_id=self.provider_id,
                    source_name=self.name,
                    url=f"https://data.worldbank.org/indicator/{ind}?locations={cc}",
                    retrieved_at=_utc_now_iso(),
                    license_note=self.license_note,
                    snippet=f"{len(clean_rows)} annual observation(s) for {cc} / {ind}.",
                    state="verified" if clean_rows else "unverified",
                )
                return ProviderQueryResult(
                    self.provider_id,
                    "verified" if clean_rows else "unverified",
                    trade_rows=clean_rows,
                    evidence=[ev],
                    message=f"Retrieved {len(clean_rows)} World Bank indicator row(s).",
                    http_status=200,
                )
            except Exception as exc:
                return ProviderQueryResult(
                    self.provider_id, "unavailable", message=f"World Bank lookup failed: {type(exc).__name__}"
                )

        return self._run_cached("macro", {"cc": cc, "ind": ind, "n": per_page}, _fetch)


def detect_optional_extractors() -> dict[str, bool]:
    """Report which optional heavy extraction libraries are installed without importing them."""
    import importlib.util

    return {
        "httpx_jsonld": True,
        "playwright": importlib.util.find_spec("playwright") is not None,
        "crawl4ai": importlib.util.find_spec("crawl4ai") is not None,
        "scrapy": importlib.util.find_spec("scrapy") is not None,
    }


# ---------------------------------------------------------------------------
# Public API Discovery Catalog (documented free/public agri & trade APIs)
# ---------------------------------------------------------------------------
PUBLIC_API_CATALOG: list[dict[str, Any]] = [
    {
        "id": "gleif",
        "name": "GLEIF Global LEI Index",
        "base_url": "https://api.gleif.org/api/v1/lei-records",
        "auth": "keyless",
        "domain": "global_company_registry",
        "license": "CC0-1.0",
    },
    {
        "id": "sec_edgar",
        "name": "SEC EDGAR Submissions & EFTS",
        "base_url": "https://data.sec.gov/submissions/",
        "auth": "keyless_user_agent",
        "domain": "public_company_filings",
        "license": "Public domain (US)",
    },
    {
        "id": "wikidata",
        "name": "Wikidata Public Knowledge Graph",
        "base_url": "https://www.wikidata.org/w/api.php",
        "auth": "keyless",
        "domain": "entity_resolution_websites",
        "license": "CC0-1.0",
    },
    {
        "id": "un_comtrade",
        "name": "UN Comtrade Public Preview / v1",
        "base_url": "https://comtradeapi.un.org/public/v1/preview/C/A/HS",
        "auth": "preview_keyless_or_subscription",
        "domain": "international_trade_flows",
        "license": "UN Comtrade Terms",
    },
    {
        "id": "companies_house",
        "name": "UK Companies House REST API",
        "base_url": "https://api.company-information.service.gov.uk",
        "auth": "api_key_free_tier",
        "domain": "uk_company_registry",
        "license": "OGL v3.0",
    },
    {
        "id": "opencorporates",
        "name": "OpenCorporates API v0.4",
        "base_url": "https://api.opencorporates.com/v0.4",
        "auth": "api_key_licensed",
        "domain": "global_company_registry",
        "license": "ODbL / Commercial",
    },
    {
        "id": "mca_india",
        "name": "India MCA Open Data (data.gov.in)",
        "base_url": "https://api.data.gov.in/resource/",
        "auth": "api_key_free_ogd",
        "domain": "india_company_registry",
        "license": "GODL-India",
    },
    {
        "id": "faostat",
        "name": "FAOSTAT Agricultural Statistics",
        "base_url": "https://fenixservices.fao.org/faostat/api/v1/en/",
        "auth": "keyless_or_portal",
        "domain": "global_agri_production",
        "license": "CC BY 4.0",
    },
    {
        "id": "world_bank",
        "name": "World Bank Indicators API v2",
        "base_url": "https://api.worldbank.org/v2/",
        "auth": "keyless",
        "domain": "macro_trade_indicators",
        "license": "CC BY 4.0",
    },
    {
        "id": "open_food_facts",
        "name": "Open Food Facts API v2",
        "base_url": "https://world.openfoodfacts.org/api/v2/",
        "auth": "keyless",
        "domain": "packaged_food_brands",
        "license": "ODbL",
    },
]
