"""ASK tool providers: Search, Fetch, Registry (Section 5.7), DatasetRunner, MonitorEvaluator.

All providers enforce SSRF guards, prompt-injection fencing, response byte caps,
and spreadsheet formula neutralization via `app.security.ask_guards`.
Optional parsers (`trafilatura`, `bs4`, `openpyxl`, `pypdf`) are lazy-imported with
clean stdlib fallbacks so core startup never fails if optional deps are absent.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.security.ask_guards import (
    DEFAULT_MAX_FETCH_BYTES,
    AskBudgetExceededError,
    ResponseSizeExceededError,
    SSRFBlockedError,
    enforce_response_byte_cap,
    sanitize_dataset_rows_for_export,
    validate_fetch_batch,
    validate_public_url,
    validate_redirect_url,
    wrap_untrusted_content,
)

from .schemas import (
    DatasetRow,
    DatasetRunResult,
    DatasetSchemaField,
    DiscoveredCompanyProfile,
    FetchRequest,
    FetchResponse,
    FetchUrlResult,
    MonitorEvalResult,
    RegistryCheckResult,
    SearchRequest,
    SearchResponse,
    SearchResultItem,
    utc_now,
)

# ---------------------------------------------------------------------------
# Section 5.7 Official Candidate Source Capability Matrix (11 India + 5 Intl)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OfficialSourceDescriptor:
    source_key: str
    name: str
    jurisdiction: str
    category: str  # official_trade | official_registry | directory | market_data
    base_url: str
    access_mode: str  # open_api_preview | bulk_download | credentialed_api | captcha_manual_review | public_web
    license_terms: str
    provides_company_contacts: bool
    provides_aggregate_flows: bool
    provides_registry_verification: bool
    notes: str


SECTION_57_SOURCES: tuple[OfficialSourceDescriptor, ...] = (
    # India (11)
    OfficialSourceDescriptor(
        source_key="dgft_iec",
        name="DGFT Importer-Exporter Code (IEC)",
        jurisdiction="IN",
        category="official_registry",
        base_url="https://www.dgft.gov.in/",
        access_mode="captcha_manual_review",
        license_terms="Govt. of India / DGFT Terms; CAPTCHA-protected lookup UI; official API requires partner onboarding.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=True,
        notes="Manual evidence review default; official API used only when DGFT_API_BASE_URL + DGFT_API_KEY configured.",
    ),
    OfficialSourceDescriptor(
        source_key="gst_portal",
        name="GST Taxpayer Search (India)",
        jurisdiction="IN",
        category="official_registry",
        base_url="https://www.gst.gov.in/",
        access_mode="captcha_manual_review",
        license_terms="GSTN Terms; public search requires CAPTCHA; automated scraping prohibited.",
        provides_company_contacts=False,
        provides_aggregate_flows=False,
        provides_registry_verification=True,
        notes="Manual GSTIN certificate review or authorized GSP/API Setu credentials only.",
    ),
    OfficialSourceDescriptor(
        source_key="mca_india",
        name="Ministry of Corporate Affairs (MCA)",
        jurisdiction="IN",
        category="official_registry",
        base_url="https://www.mca.gov.in/",
        access_mode="captcha_manual_review",
        license_terms="MCA Terms; CIN/LLPIN portal requires session/CAPTCHA or paid V3 API access.",
        provides_company_contacts=False,
        provides_aggregate_flows=False,
        provides_registry_verification=True,
        notes="Mark restricted_manual unless authorized MCA/API Setu credentials are configured.",
    ),
    OfficialSourceDescriptor(
        source_key="apeda_portal",
        name="APEDA Exporter & e-RCMC Portal",
        jurisdiction="IN",
        category="official_trade",
        base_url="https://apeda.gov.in/",
        access_mode="public_web",
        license_terms="Govt. of India / APEDA public portal terms; no mass personal contact harvesting.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=True,
        notes="Supports e-RCMC document upload verification and public commodity guidance.",
    ),
    OfficialSourceDescriptor(
        source_key="apeda_agriexchange",
        name="APEDA AgriExchange",
        jurisdiction="IN",
        category="official_trade",
        base_url="https://agriexchange.apeda.gov.in/",
        access_mode="public_web",
        license_terms="APEDA AgriExchange Terms; aggregate export statistics by HS code and destination.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Aggregate trade statistics only; never synthesized into company shipment leads.",
    ),
    OfficialSourceDescriptor(
        source_key="apeda_farmer_connect",
        name="APEDA Farmer Connect",
        jurisdiction="IN",
        category="directory",
        base_url="https://farmerconnect.apeda.gov.in/",
        access_mode="public_web",
        license_terms="APEDA Farmer Connect FPO/farmer portal terms; permitted discovery only.",
        provides_company_contacts=True,
        provides_aggregate_flows=False,
        provides_registry_verification=False,
        notes="Permitted FPO/exporter discovery subject to explicit opt-in outreach gating.",
    ),
    OfficialSourceDescriptor(
        source_key="fssai_foscos",
        name="FSSAI FoSCoS Food Licensing",
        jurisdiction="IN",
        category="official_registry",
        base_url="https://foscos.fssai.gov.in/",
        access_mode="captcha_manual_review",
        license_terms="FSSAI FoSCoS portal terms; licence verification uses CAPTCHA-gated public UI.",
        provides_company_contacts=False,
        provides_aggregate_flows=False,
        provides_registry_verification=True,
        notes="Manual licence number + certificate evidence verification.",
    ),
    OfficialSourceDescriptor(
        source_key="agmarknet",
        name="AGMARKNET Mandi Arrivals & Prices",
        jurisdiction="IN",
        category="market_data",
        base_url="https://agmarknet.gov.in/",
        access_mode="public_web",
        license_terms="Directorate of Marketing & Inspection (Govt. of India) public mandi data.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Wholesale agricultural market price benchmarks.",
    ),
    OfficialSourceDescriptor(
        source_key="enam",
        name="e-NAM (National Agriculture Market)",
        jurisdiction="IN",
        category="market_data",
        base_url="https://www.enam.gov.in/",
        access_mode="public_web",
        license_terms="SFAC / e-NAM public market portal terms.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Mandi market discovery; intermittent timeout observed on portal probes.",
    ),
    OfficialSourceDescriptor(
        source_key="trade_connect_india",
        name="Trade Connect India",
        jurisdiction="IN",
        category="official_trade",
        base_url="https://www.trade.gov.in/",
        access_mode="public_web",
        license_terms="Ministry of Commerce & Industry Trade Connect public guidance.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Export procedures, FTA/tariff guidance, and trade promotion resources.",
    ),
    OfficialSourceDescriptor(
        source_key="data_gov_in",
        name="Open Government Data (data.gov.in)",
        jurisdiction="IN",
        category="official_trade",
        base_url="https://data.gov.in/",
        access_mode="credentialed_api",
        license_terms="Government Open Data License - India (GODL); optional DATA_GOV_IN_API_KEY.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Permitted agriculture datasets when API key configured or manual CSV download.",
    ),
    # International (5)
    OfficialSourceDescriptor(
        source_key="un_comtrade",
        name="UN Comtrade Database",
        jurisdiction="INTL",
        category="official_trade",
        base_url="https://comtradeplus.un.org/",
        access_mode="open_api_preview",
        license_terms="UN Comtrade Terms of Use; aggregate HS trade statistics only.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Public preview API (<=500 rows) + optional UN_COMTRADE_SUBSCRIPTION_KEY.",
    ),
    OfficialSourceDescriptor(
        source_key="faostat",
        name="FAOSTAT (FAO)",
        jurisdiction="INTL",
        category="official_trade",
        base_url="https://www.fao.org/faostat/",
        access_mode="bulk_download",
        license_terms="CC BY 4.0 / FAO Statistical Terms; attribution required.",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Prefer official bulk ZIP/manual import over unstable fenixservices endpoint.",
    ),
    OfficialSourceDescriptor(
        source_key="itc_trade_map",
        name="ITC Trade Map",
        jurisdiction="INTL",
        category="official_trade",
        base_url="https://www.trademap.org/",
        access_mode="captcha_manual_review",
        license_terms="ITC Trade Map Terms; login/anti-bot gated (HTTP 403 automated).",
        provides_company_contacts=False,
        provides_aggregate_flows=True,
        provides_registry_verification=False,
        notes="Manual authorized export import only; never bypasses anti-bot.",
    ),
    OfficialSourceDescriptor(
        source_key="uk_companies_house",
        name="UK Companies House",
        jurisdiction="GB",
        category="official_registry",
        base_url="https://find-and-update.company-information.service.gov.uk/",
        access_mode="credentialed_api",
        license_terms="UK Open Government Licence v3.0; optional UK_COMPANIES_HOUSE_API_KEY.",
        provides_company_contacts=False,
        provides_aggregate_flows=False,
        provides_registry_verification=True,
        notes="Official REST API when API key configured; public web search fallback.",
    ),
    OfficialSourceDescriptor(
        source_key="eu_vies",
        name="EU VIES VAT Validation",
        jurisdiction="EU",
        category="official_registry",
        base_url="https://ec.europa.eu/taxation_customs/vies/",
        access_mode="public_web",
        license_terms="European Commission VIES Terms; rate-limited VAT number validation.",
        provides_company_contacts=False,
        provides_aggregate_flows=False,
        provides_registry_verification=True,
        notes="Official REST endpoint when EU_VIES_LIVE_ENABLED=true and VAT ID supplied.",
    ),
)


class _StdlibHtmlExtractor(HTMLParser):
    """Minimal zero-dependency fallback HTML parser for text, links, images, and title."""

    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.in_ignored = False
        self.in_title = False
        self.title = ""
        self.text_parts: list[str] = []
        self.links: list[str] = []
        self.images: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = dict(attrs)
        if t in ("script", "style", "noscript"):
            self.in_ignored = True
        elif t == "title":
            self.in_title = True
        elif t == "a" and attr_map.get("href"):
            href = urljoin(self.base_url, str(attr_map["href"]))
            if href.startswith(("http://", "https://")) and href not in self.links:
                self.links.append(href)
        elif t == "img" and attr_map.get("src"):
            src = urljoin(self.base_url, str(attr_map["src"]))
            if src.startswith(("http://", "https://")) and src not in self.images:
                self.images.append(src)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self.in_ignored = False
        elif t == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_ignored:
            return
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        if self.in_title:
            self.title = (self.title + " " + cleaned).strip()
        else:
            self.text_parts.append(cleaned)


class SearchProvider:
    """Private SearXNG JSON search with curated Section 5.7 official source fallback."""

    def __init__(self, searxng_base_url: str | None = None, timeout_seconds: float = 10.0) -> None:
        self.searxng_base_url = (searxng_base_url or os.getenv("SEARXNG_BASE_URL", "")).strip().rstrip("/")
        self.timeout_seconds = timeout_seconds

    def is_searxng_configured(self) -> bool:
        return bool(self.searxng_base_url)

    def search(self, request: SearchRequest) -> SearchResponse:
        errors: list[str] = []
        results: list[SearchResultItem] = []

        # 1. Try private SearXNG JSON if configured
        if self.searxng_base_url:
            try:
                query = request.query
                if request.allowed_domains:
                    sites = " OR ".join(f"site:{d}" for d in request.allowed_domains[:5])
                    query = f"({query}) ({sites})"
                resp = httpx.get(
                    f"{self.searxng_base_url}/search",
                    params={
                        "q": query,
                        "format": "json",
                        "language": request.language,
                    },
                    timeout=self.timeout_seconds,
                )
                resp.raise_for_status()
                data = resp.json()
                raw_results = data.get("results", []) if isinstance(data, dict) else []
                for item in raw_results:
                    url = str(item.get("url", "")).strip()
                    if not url:
                        continue
                    domain = (urlparse(url).hostname or "").lower()
                    if request.blocked_domains and any(domain == b or domain.endswith(f".{b}") for b in request.blocked_domains):
                        continue
                    if request.allowed_domains and not any(domain == a or domain.endswith(f".{a}") for a in request.allowed_domains):
                        continue
                    results.append(
                        SearchResultItem(
                            title=str(item.get("title") or domain or url)[:250],
                            url=url,
                            snippet=str(item.get("content") or "")[:500],
                            source_provider=f"searxng:{item.get('engine', 'aggregate')}",
                            domain=domain,
                        )
                    )
                    if len(results) >= request.limit:
                        break
                if results:
                    return SearchResponse(
                        query=request.query,
                        provider_used="searxng",
                        results=results,
                        upstream_errors=errors,
                        degraded=False,
                    )
            except (httpx.HTTPError, ValueError, OSError) as exc:
                errors.append(f"SearXNG search unavailable ({type(exc).__name__}); using curated source registry.")

        # 2. Fallback: curated official public agricultural portals matching country/query (zero fabricated leads)
        q_lower = request.query.lower()
        target_country = (request.country or "").upper()
        for src in SECTION_57_SOURCES:
            domain = (urlparse(src.base_url).hostname or "").lower()
            if request.blocked_domains and any(domain == b or domain.endswith(f".{b}") for b in request.blocked_domains):
                continue
            if request.allowed_domains and not any(domain == a or domain.endswith(f".{a}") for a in request.allowed_domains):
                continue
            if target_country and src.jurisdiction not in (target_country, "INTL"):
                # Still include India export portals when searching Indian goods abroad
                if not ("india" in q_lower and src.jurisdiction == "IN"):
                    continue
            results.append(
                SearchResultItem(
                    title=f"{src.name} ({src.jurisdiction})",
                    url=src.base_url,
                    snippet=f"[{src.access_mode}] {src.notes} Terms: {src.license_terms}",
                    source_provider=f"curated_registry:{src.source_key}",
                    domain=domain,
                )
            )
            if len(results) >= request.limit:
                break

        return SearchResponse(
            query=request.query,
            provider_used="curated_source_registry",
            results=results,
            upstream_errors=errors,
            degraded=bool(self.searxng_base_url),
        )


class FetchProvider:
    """SSRF-protected public URL fetcher with cache, selectors, and PDF/HTML extraction."""

    def __init__(self, *, timeout_seconds: float = 12.0, cache_ttl_seconds: int = 300) -> None:
        self.timeout_seconds = timeout_seconds
        self.cache_ttl_seconds = cache_ttl_seconds
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, FetchUrlResult]] = {}

    def fetch_batch(self, request: FetchRequest) -> FetchResponse:
        if len(request.urls) > 10:
            raise AskBudgetExceededError("fetch_batch_urls", len(request.urls), 10)

        results: list[FetchUrlResult] = []
        rejected: list[str] = []

        # Validate URLs individually so one blocked URL is reported cleanly without crashing whole batch
        valid_urls: list[str] = []
        for raw_url in request.urls:
            try:
                validate_fetch_batch([raw_url], max_batch=10)
                valid_urls.append(raw_url)
            except SSRFBlockedError as exc:
                rejected.append(raw_url)
                results.append(
                    FetchUrlResult(
                        url=raw_url,
                        ok=False,
                        format=request.format,
                        error=f"SSRF policy blocked URL ({exc.code}): {exc}",
                    )
                )

        for url in valid_urls:
            cache_key = f"{url}|{request.format}|{','.join(request.include_selectors)}|{','.join(request.exclude_selectors)}"
            if request.cache_preference == "prefer_cache":
                with self._lock:
                    cached = self._cache.get(cache_key)
                    if cached and (time.monotonic() - cached[0]) <= self.cache_ttl_seconds:
                        hit = cached[1].model_copy(deep=True)
                        hit.from_cache = True
                        results.append(hit)
                        continue

            res = self._fetch_single(url, request)
            if res.ok:
                with self._lock:
                    self._cache[cache_key] = (time.monotonic(), res.model_copy(deep=True))
            results.append(res)

        return FetchResponse(results=results, rejected_urls=rejected)

    def _fetch_single(self, url: str, request: FetchRequest) -> FetchUrlResult:
        current_url = url
        max_redirects = 4
        try:
            with httpx.Client(follow_redirects=False, timeout=self.timeout_seconds) as client:
                resp: httpx.Response | None = None
                for _ in range(max_redirects + 1):
                    resp = client.get(
                        current_url,
                        headers={"User-Agent": "AGROVERSE-AI-ASK/2.5 (+public-research)"},
                    )
                    if resp.is_redirect and "location" in resp.headers:
                        next_url = urljoin(current_url, resp.headers["location"])
                        validate_redirect_url(next_url)
                        current_url = next_url
                        continue
                    break
                assert resp is not None
                enforce_response_byte_cap(len(resp.content), DEFAULT_MAX_FETCH_BYTES)
        except (SSRFBlockedError, ResponseSizeExceededError) as exc:
            return FetchUrlResult(url=url, ok=False, format=request.format, error=str(exc))
        except (httpx.HTTPError, OSError) as exc:
            return FetchUrlResult(
                url=url,
                ok=False,
                format=request.format,
                error=f"HTTP fetch failed: {type(exc).__name__}",
            )

        content_type = resp.headers.get("content-type", "").lower()
        if resp.status_code >= 400:
            return FetchUrlResult(
                url=url,
                final_url=current_url,
                http_status=resp.status_code,
                ok=False,
                format=request.format,
                error=f"Upstream returned HTTP {resp.status_code}",
            )

        extracted_text = ""
        metadata: dict[str, Any] = {"content_type": content_type}
        links: list[str] = []
        images: list[str] = []

        if "application/pdf" in content_type or current_url.lower().endswith(".pdf"):
            extracted_text = self._extract_pdf_text(resp.content)
            metadata["parser"] = "pypdf"
        elif "application/json" in content_type:
            extracted_text = resp.text
            metadata["parser"] = "json"
        else:
            extracted_text, meta_html, links, images = self._extract_html(
                resp.text,
                current_url,
                request.format,
                request.include_selectors,
                request.exclude_selectors,
                request.extract_links,
                request.extract_images,
            )
            metadata.update(meta_html)

        fenced = wrap_untrusted_content(extracted_text, source_label=current_url, max_chars=12_000)
        metadata["injection_signals"] = fenced["injection_signals"]
        metadata["truncated"] = fenced["truncated"]

        structured_data = None
        if request.format == "json":
            try:
                parsed = json.loads(resp.text)
                structured_data = parsed if isinstance(parsed, dict) else {"data": parsed}
            except ValueError:
                structured_data = {"raw_text": fenced["wrapped_text"]}

        return FetchUrlResult(
            url=url,
            final_url=current_url,
            http_status=resp.status_code,
            ok=True,
            format=request.format,
            content=fenced["wrapped_text"],
            structured_data=structured_data,
            metadata=metadata if request.extract_metadata else {},
            links=links if request.extract_links else [],
            images=images if request.extract_images else [],
            retrieved_at=utc_now(),
        )

    @staticmethod
    def _extract_pdf_text(raw_bytes: bytes) -> str:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [page.extract_text() or "" for page in reader.pages[:20]]
            return "\n\n".join(pages).strip()
        except ImportError:
            return "[PDF received; install 'pypdf' to extract text]"
        except Exception as exc:
            return f"[PDF extraction error: {type(exc).__name__}]"

    @staticmethod
    def _extract_html(
        html: str,
        base_url: str,
        fmt: str,
        include_selectors: list[str],
        exclude_selectors: list[str],
        extract_links: bool,
        extract_images: bool,
    ) -> tuple[str, dict[str, Any], list[str], list[str]]:
        meta: dict[str, Any] = {}
        links: list[str] = []
        images: list[str] = []
        working_html = html

        # Try BeautifulSoup4 for CSS selector filtering + links/images/metadata
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "lxml" if _module_available("lxml") else "html.parser")
            if soup.title and soup.title.string:
                meta["title"] = soup.title.string.strip()
            for sel in exclude_selectors:
                for node in soup.select(sel):
                    node.decompose()
            if include_selectors:
                selected = []
                for sel in include_selectors:
                    selected.extend(str(node) for node in soup.select(sel))
                working_html = "\n".join(selected) if selected else str(soup)
            else:
                working_html = str(soup)

            if extract_links:
                for a in soup.find_all("a", href=True):
                    href = urljoin(base_url, str(a["href"]))
                    if href.startswith(("http://", "https://")) and href not in links:
                        links.append(href)
            if extract_images:
                for img in soup.find_all("img", src=True):
                    src = urljoin(base_url, str(img["src"]))
                    if src.startswith(("http://", "https://")) and src not in images:
                        images.append(src)
            meta["parser"] = "beautifulsoup4"
            text_fallback = soup.get_text("\n", strip=True)
        except ImportError:
            parser = _StdlibHtmlExtractor(base_url)
            parser.feed(html)
            if parser.title:
                meta["title"] = parser.title
            links = parser.links if extract_links else []
            images = parser.images if extract_images else []
            meta["parser"] = "stdlib_html"
            text_fallback = "\n".join(parser.text_parts)

        # Try Trafilatura for clean markdown/text extraction when requested
        if fmt == "markdown" and not include_selectors:
            try:
                import trafilatura

                extracted = trafilatura.extract(
                    working_html,
                    output_format="markdown",
                    include_links=extract_links,
                )
                if extracted:
                    meta["extractor"] = "trafilatura"
                    return extracted, meta, links[:50], images[:30]
            except ImportError:
                pass
            except Exception:
                pass

        return text_fallback, meta, links[:50], images[:30]


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


class RegistryProvider:
    """Section 5.7 official source capability catalog & truthful verification provider."""

    @staticmethod
    def list_sources() -> list[dict[str, Any]]:
        return [
            {
                "source_key": s.source_key,
                "name": s.name,
                "jurisdiction": s.jurisdiction,
                "category": s.category,
                "base_url": s.base_url,
                "access_mode": s.access_mode,
                "license_terms": s.license_terms,
                "provides_company_contacts": s.provides_company_contacts,
                "provides_aggregate_flows": s.provides_aggregate_flows,
                "provides_registry_verification": s.provides_registry_verification,
                "notes": s.notes,
            }
            for s in SECTION_57_SOURCES
        ]

    @staticmethod
    def check_registry(
        *,
        registry_type: str,
        country_code: str,
        registration_id: str | None = None,
        company_name: str | None = None,
    ) -> RegistryCheckResult:
        """Check official registry only when permitted/configured; else return restricted_manual."""
        reg = registry_type.strip().upper()
        cc = country_code.strip().upper()
        masked = _mask_reg_id(registration_id)

        if reg == "UK_COMPANIES_HOUSE" and os.getenv("UK_COMPANIES_HOUSE_API_KEY", "").strip():
            api_key = os.environ["UK_COMPANIES_HOUSE_API_KEY"].strip()
            query = registration_id or company_name or ""
            if query:
                try:
                    url = (
                        f"https://api.company-information.service.gov.uk/company/{registration_id}"
                        if registration_id
                        else "https://api.company-information.service.gov.uk/search/companies"
                    )
                    validate_public_url(url)
                    params = None if registration_id else {"q": query, "items_per_page": 1}
                    resp = httpx.get(url, params=params, auth=(api_key, ""), timeout=8.0)
                    if resp.status_code == 200:
                        data = resp.json()
                        return RegistryCheckResult(
                            registry_type=reg,
                            jurisdiction="GB",
                            identifier_masked=masked,
                            status="verified",
                            source_url="https://find-and-update.company-information.service.gov.uk/",
                            raw_summary={"company_status": data.get("company_status") or "found"},
                        )
                    if resp.status_code == 404:
                        return RegistryCheckResult(
                            registry_type=reg,
                            jurisdiction="GB",
                            identifier_masked=masked,
                            status="not_found",
                            source_url="https://find-and-update.company-information.service.gov.uk/",
                        )
                except (httpx.HTTPError, SSRFBlockedError, ValueError) as exc:
                    return RegistryCheckResult(
                        registry_type=reg,
                        jurisdiction="GB",
                        identifier_masked=masked,
                        status="error",
                        source_url="https://find-and-update.company-information.service.gov.uk/",
                        limitations=f"Companies House lookup error: {type(exc).__name__}",
                    )

        if reg == "EU_VIES" and os.getenv("EU_VIES_LIVE_ENABLED", "").strip().lower() in {"1", "true", "yes"} and registration_id:
            vat_clean = re.sub(r"[^A-Za-z0-9]", "", registration_id)
            if len(vat_clean) >= 4:
                member_state = vat_clean[:2].upper()
                vat_num = vat_clean[2:]
                vies_url = f"https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{member_state}/vat/{vat_num}"
                try:
                    validate_public_url(vies_url)
                    resp = httpx.get(vies_url, timeout=8.0)
                    if resp.status_code == 200:
                        data = resp.json()
                        valid = bool(data.get("isValid"))
                        return RegistryCheckResult(
                            registry_type=reg,
                            jurisdiction=member_state,
                            identifier_masked=masked,
                            status="verified" if valid else "not_found",
                            source_url="https://ec.europa.eu/taxation_customs/vies/",
                            raw_summary={"name": data.get("name")},
                        )
                except (httpx.HTTPError, SSRFBlockedError, ValueError) as exc:
                    return RegistryCheckResult(
                        registry_type=reg,
                        jurisdiction=cc,
                        identifier_masked=masked,
                        status="error",
                        source_url="https://ec.europa.eu/taxation_customs/vies/",
                        limitations=f"EU VIES error: {type(exc).__name__}",
                    )

        source_urls = {
            "IEC": "https://www.dgft.gov.in/",
            "GSTIN": "https://www.gst.gov.in/",
            "CIN_LLPIN": "https://www.mca.gov.in/",
            "APEDA_RCMC": "https://apeda.gov.in/",
            "FSSAI": "https://foscos.fssai.gov.in/",
            "UK_COMPANIES_HOUSE": "https://find-and-update.company-information.service.gov.uk/",
            "EU_VIES": "https://ec.europa.eu/taxation_customs/vies/",
        }
        return RegistryCheckResult(
            registry_type=reg,
            jurisdiction=cc,
            identifier_masked=masked,
            status="restricted_manual",
            source_url=source_urls.get(reg, "https://www.dgft.gov.in/"),
            limitations=(
                "Official portal requires CAPTCHA, manual session, or partner API credentials; "
                "use manual evidence upload & moderator verification."
            ),
        )


def _mask_reg_id(reg_id: str | None) -> str | None:
    if not reg_id:
        return None
    s = reg_id.strip()
    if len(s) <= 4:
        return "****"
    return f"{s[:2]}***{s[-2:]}"


class DatasetRunner:
    """Validates, deduplicates, tracks per-cell provenance, and exports datasets."""

    @staticmethod
    def build_dataset(
        *,
        dataset_name: str,
        schema_fields: list[DatasetSchemaField],
        companies: list[DiscoveredCompanyProfile],
        max_rows: int = 50,
    ) -> DatasetRunResult:
        fields = schema_fields or [
            DatasetSchemaField(name="legal_name", field_type="string", required=True),
            DatasetSchemaField(name="country_code", field_type="string", required=False),
            DatasetSchemaField(name="company_type", field_type="string", required=False),
            DatasetSchemaField(name="website", field_type="url", required=False),
            DatasetSchemaField(name="primary_email", field_type="email", required=False),
            DatasetSchemaField(name="buyer_activity_status", field_type="string", required=False),
            DatasetSchemaField(name="verification_state", field_type="string", required=False),
        ]

        rows: list[DatasetRow] = []
        seen_keys: set[str] = set()
        warnings: list[str] = []

        for comp in companies:
            if len(rows) >= max_rows:
                break
            dedupe_key = f"{comp.legal_name.strip().lower()}::{(comp.country_code or 'UNK').upper()}"
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            primary_email = next(
                (c.normalized_value for c in comp.contacts if c.contact_type == "email"),
                None,
            )
            primary_phone = next(
                (c.normalized_value for c in comp.contacts if c.contact_type == "phone"),
                None,
            )
            flat_map: dict[str, Any] = {
                "legal_name": comp.legal_name,
                "trading_name": comp.trading_name,
                "country_code": comp.country_code,
                "city": comp.city,
                "company_type": comp.company_type,
                "website": comp.website,
                "primary_email": primary_email,
                "primary_phone": primary_phone,
                "hs_codes": ", ".join(comp.hs_codes) if comp.hs_codes else None,
                "buyer_activity_status": comp.buyer_activity_status.value,
                "verification_state": comp.verification_state.value,
                "overall_score": comp.lead_score.overall_score if comp.lead_score else None,
            }

            row_data: dict[str, Any] = {}
            cell_prov: dict[str, dict[str, Any]] = {}
            null_reasons: dict[str, str] = {}

            for f in fields:
                val = flat_map.get(f.name)
                if val is None or val == "":
                    row_data[f.name] = None
                    null_reasons[f.name] = comp.null_reasons.get(f.name, "not_found").value if hasattr(comp.null_reasons.get(f.name, "not_found"), "value") else str(comp.null_reasons.get(f.name, "not_found"))
                else:
                    row_data[f.name] = val
                matching_ev = next((ev for ev in comp.evidences if ev.field_name == f.name), None)
                if matching_ev:
                    cell_prov[f.name] = {
                        "source_url": matching_ev.source_url,
                        "retrieved_at": matching_ev.retrieved_at.isoformat(),
                        "status": matching_ev.verification_status,
                    }
                elif comp.evidences:
                    cell_prov[f.name] = {
                        "source_url": comp.evidences[0].source_url,
                        "retrieved_at": comp.evidences[0].retrieved_at.isoformat(),
                        "status": comp.verification_state.value,
                    }

            rows.append(
                DatasetRow(
                    dedupe_key=dedupe_key,
                    row_data=row_data,
                    cell_provenance=cell_prov,
                    null_reasons=null_reasons,
                )
            )

        return DatasetRunResult(
            dataset_name=dataset_name,
            schema_fields=fields,
            rows=rows,
            partial=len(companies) > max_rows,
            warnings=warnings,
        )

    @staticmethod
    def export_dataset(
        dataset: DatasetRunResult,
        *,
        fmt: str = "csv",
    ) -> tuple[bytes, str, str]:
        """Serialize dataset to CSV, XLSX, or JSON with formula-injection neutralization.

        Returns `(payload_bytes, media_type, file_extension)`.
        """
        fmt_lower = fmt.strip().lower()
        headers = [f.name for f in dataset.schema_fields] + ["source_urls", "null_reasons"]
        raw_rows: list[list[object]] = []
        for row in dataset.rows:
            urls = sorted(
                {str(p.get("source_url")) for p in row.cell_provenance.values() if p.get("source_url")}
            )
            vals = [row.row_data.get(f.name) for f in dataset.schema_fields]
            vals.append("; ".join(urls))
            vals.append(json.dumps(row.null_reasons, sort_keys=True) if row.null_reasons else "")
            raw_rows.append(vals)

        if fmt_lower == "json":
            payload = json.dumps(dataset.model_dump(mode="json"), indent=2).encode("utf-8")
            return payload, "application/json", "json"

        safe_headers, safe_rows = sanitize_dataset_rows_for_export(headers, raw_rows)

        if fmt_lower == "xlsx":
            from openpyxl import Workbook

            wb = Workbook()
            ws = wb.active
            assert ws is not None
            ws.title = "ASK_Dataset"
            ws.append(safe_headers)
            for r in safe_rows:
                ws.append(r)
            buf = io.BytesIO()
            wb.save(buf)
            return (
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "xlsx",
            )

        # Default CSV
        text_buf = io.StringIO()
        writer = csv.writer(text_buf)
        writer.writerow(safe_headers)
        writer.writerows(safe_rows)
        return text_buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", "csv"


class MonitorEvaluator:
    """Evaluates monitored public URLs/topics and generates deduplicated snapshot diffs."""

    def __init__(self, fetch_provider: FetchProvider | None = None) -> None:
        self.fetch_provider = fetch_provider or FetchProvider()

    def evaluate_url_monitor(
        self,
        *,
        rule_id: str,
        target_url: str,
        previous_hash: str | None = None,
        previous_excerpt: str | None = None,
        condition_prompt: str = "",
    ) -> MonitorEvalResult:
        res = self.fetch_provider.fetch_batch(
            FetchRequest(urls=[target_url], format="text", cache_preference="bypass_cache")
        )
        first = res.results[0]
        if not first.ok:
            return MonitorEvalResult(
                rule_id=rule_id,
                target_value=target_url,
                status="failed",
                error=first.error or "Fetch failed",
            )

        # Strip untrusted wrapper tags before hashing content
        body = re.sub(r"</?untrusted_external_data[^>]*>", "", first.content).strip()
        normalized = "\n".join(line.strip() for line in body.splitlines() if line.strip())
        snap_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        excerpt = normalized[:1200]

        if previous_hash is None:
            return MonitorEvalResult(
                rule_id=rule_id,
                target_value=target_url,
                status="changed",
                snapshot_hash=snap_hash,
                diff_summary="Initial baseline snapshot captured.",
                snapshot_excerpt=excerpt,
                alert_dedupe_key=f"{rule_id}:{snap_hash[:16]}",
                should_notify=True,
            )

        if snap_hash == previous_hash:
            return MonitorEvalResult(
                rule_id=rule_id,
                target_value=target_url,
                status="unchanged",
                snapshot_hash=snap_hash,
                diff_summary="No content changes detected.",
                snapshot_excerpt=excerpt,
                should_notify=False,
            )

        prev_lines = (previous_excerpt or "").splitlines()
        new_lines = excerpt.splitlines()
        diff_lines = list(difflib.unified_diff(prev_lines, new_lines, lineterm="", n=2))
        diff_summary = "\n".join(diff_lines[:20]) if diff_lines else "Content hash changed."

        condition_tokens = [t for t in (condition_prompt or "").lower().split() if len(t) >= 4]
        should_notify = True
        if condition_tokens:
            should_notify = any(tok in normalized.lower() for tok in condition_tokens)

        return MonitorEvalResult(
            rule_id=rule_id,
            target_value=target_url,
            status="changed",
            snapshot_hash=snap_hash,
            diff_summary=diff_summary,
            snapshot_excerpt=excerpt,
            alert_dedupe_key=f"{rule_id}:{snap_hash[:16]}",
            should_notify=should_notify,
        )
