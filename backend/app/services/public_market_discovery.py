"""Read-only, independently sourced public market previews. No paid providers."""

from __future__ import annotations

import re
import threading
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.trade_ai.ask.orchestrator import _public_price_rows
from app.trade_ai.ask.providers import FetchProvider, SearchProvider
from app.trade_ai.ask.schemas import FetchRequest, FetchUrlResult, SearchRequest

# Public supplier price pages, reviewed for this preview. These are external
# sources, and must never be represented as registered AGROVERSE companies.
SUPPLIER_PAGES = {
    "https://www.skrmindia.com/indian-rice-price.html": "Shree Krishna Rice Mills",
    "https://www.virasatinternationals.com/pricing": "Virasat Internationals",
    "https://kumudgroup.com/indian-rice-price/": "Kumud Group",
    "https://www.ssglobalfood.com/blog/10": "SS Global Foods",
}
# Public notice URLs discovered through the UNGM public search. Each is fetched
# again and expires automatically; no notice text or dates are stored here.
NOTICE_SEEDS = (
    "https://www.ungm.org/Public/Notice/326072",
    "https://www.ungm.org/Public/Notice/325997",
    "https://www.ungm.org/Public/Notice/323633",
)

_lock = threading.Lock()
_cached: dict | None = None
_expires = 0.0
_refreshing = False
_TTL = 900


def _normalized_name(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _supplier_identity_supported(page: FetchUrlResult, name: str) -> bool:
    normalized = _normalized_name(name)
    if not normalized:
        return False
    title = _normalized_name(str(page.metadata.get("title") or ""))
    lines = [_normalized_name(line) for line in page.content.splitlines()[:12]]
    return (bool(re.search(r"\b" + re.escape(normalized) + r"\b", title))
            or any(line == normalized or line.startswith(normalized + " is ") for line in lines))


def _notice(page: FetchUrlResult, now: datetime) -> dict | None:
    """Only surface original UNGM notices with explicit current status and deadline."""
    url = page.final_url or page.url
    def notice_id(value: str) -> str | None:
        try:
            parsed = urlsplit(value)
            if (parsed.scheme != "https" or parsed.hostname not in {"www.ungm.org", "ungm.org"}
                    or parsed.username or parsed.password or parsed.port not in (None, 443)):
                return None
            match = re.fullmatch(r"/Public/Notice/(\d+)", parsed.path)
            return match.group(1) if match else None
        except ValueError:
            return None

    if (not page.ok or page.from_cache or not notice_id(url) or notice_id(page.url) != notice_id(url)
            or page.retrieved_at.tzinfo is None or not timedelta(0) <= now - page.retrieved_at <= timedelta(days=1)):
        return None
    published_match = re.search(r"(?im)^\s*Published on:[ \t]*(\d{2}-[A-Za-z]{3}-\d{4})\b", page.content)
    deadline_match = re.search(r"(?im)^\s*Deadline on:[ \t]*(\d{2}-[A-Za-z]{3}-\d{4})\b", page.content)
    header = re.split(r"(?im)^[ \t]*(?:#{1,6}[ \t]*)?Description[ \t\r]*$", page.content, maxsplit=1)[0]
    status_value = r"(open|active|expired|closed|cancelled|canceled|withdrawn|awarded)"
    statuses = re.findall(r"(?im)^[ \t]*Status:[ \t]*" + status_value + r"[ \t\r]*$", header)
    if deadline_match:
        following = page.content[deadline_match.end():].splitlines()[1:2]
        if following:
            bare = re.fullmatch(r"[ \t]*" + status_value + r"[ \t\r]*", following[0], re.I)
            if bare:
                statuses.append(bare.group(1))
    # A Description heading alone does not establish an open notice.
    if not published_match or not deadline_match or not statuses or any(s.lower() not in {"active", "open"} for s in statuses):
        return None
    try:
        # A date-only comparison with a one-day buffer avoids assuming the source timezone.
        deadline = datetime.strptime(deadline_match.group(1), "%d-%b-%Y").date()
        published = datetime.strptime(published_match.group(1), "%d-%b-%Y").date()
    except ValueError:
        return None
    if deadline.toordinal() <= now.date().toordinal() + 1 or published > now.date() or published >= deadline:
        return None
    title = str(page.metadata.get("title") or "").split(" - UNGM")[0].strip()
    if re.search(r"\b(?:cancelled|canceled|withdrawn|closed|awarded)\b", title, re.I):
        return None
    if not re.search(r"\b(?:rice|food|grain|cereal|pulse|maize|wheat|agricultural|crop|tomato)\b", title, re.I):
        return None
    if not re.search(r"\b(?:invitation to bid|request for proposal|supply|procurement)\b", title, re.I):
        return None
    return {"title": title[:220], "source_url": url, "published_on": published.isoformat(),
            "deadline": deadline.isoformat(), "checked_at": page.retrieved_at.isoformat(), "source": "UNGM"}


def public_market_preview() -> dict:
    global _refreshing
    settings = get_settings()
    if not settings.ASK_PUBLIC_WEB_ENABLED or settings.STAGING_OFFLINE_PROVIDERS:
        return {"suppliers": [], "products": [], "notices": [], "status": "disabled"}
    with _lock:
        if _cached is not None and time.monotonic() < _expires:
            return _cached
        if not _refreshing:
            _refreshing = True
            threading.Thread(target=_refresh_preview, name="public-market-preview", daemon=True).start()
        return {"suppliers": [], "products": [], "notices": [], "status": "refreshing"}


def _refresh_preview() -> None:
    global _cached, _expires, _refreshing
    try:
        result = _load_preview()
    except Exception:
        # A provider failure must not take down the homepage or leave a stuck refresh.
        result = {"suppliers": [], "products": [], "notices": [], "status": "unavailable"}
    with _lock:
        _cached = result
        _expires = time.monotonic() + (_TTL if result["suppliers"] or result["notices"] else 60)
        _refreshing = False


def _load_preview() -> dict:
    settings = get_settings()
    if not settings.ASK_PUBLIC_WEB_ENABLED or settings.STAGING_OFFLINE_PROVIDERS:
        return {"suppliers": [], "products": [], "notices": [], "status": "disabled"}
    fetch = FetchProvider(timeout_seconds=12, tinyfish_mode="disabled")
    suppliers: list[dict[str, str]] = []
    products: list[dict[str, str]] = []
    notices = []
    checks = {"supplier_pages": "unavailable", "notice_search": "unavailable", "notice_pages": "unavailable"}

    def page_check(pages: list[FetchUrlResult]) -> str:
        if not pages or not any(p.ok for p in pages):
            return "unavailable"
        return "checked" if all(p.ok for p in pages) else "partial"

    try:
        pages = fetch.fetch_batch(FetchRequest(urls=list(SUPPLIER_PAGES), discovery_only=True, allow_paid_integrations=False,
                                                cache_preference="bypass_cache")).results
        checks["supplier_pages"] = page_check(pages)
        for page in pages:
            name = SUPPLIER_PAGES.get(page.url)
            final = urlsplit(page.final_url or page.url)
            original = urlsplit(page.url)
            if (not page.ok or page.from_cache or not name or final.scheme != "https"
                    or final.hostname != original.hostname or final.username or final.password or final.port not in (None, 443)):
                continue
            # The configured URL identifies the candidate, but the page must
            # also identify the supplier before a price is attributed to it.
            if not _supplier_identity_supported(page, name):
                continue
            rows = _public_price_rows(page, "basmati rice")
            if not rows:
                continue
            source = {"supplier": name, "source_url": page.final_url or page.url,
                      "checked_at": page.retrieved_at.isoformat()}
            suppliers.append(source)
            products.extend({**source, **{k: row[k] for k in ("product", "price", "currency", "unit", "moq", "basis", "excerpt")}}
                            for row in rows[:2])
    except (httpx.HTTPError, OSError, RuntimeError, ValueError):
        pass
    urls = list(NOTICE_SEEDS)
    try:
        search_provider = SearchProvider(timeout_seconds=8, tinyfish_mode="disabled")
        search_provider.searxng_base_url = ""  # This public sidecar does not use configured private search.
        search = search_provider.search(SearchRequest(
            query="food agricultural procurement invitation to bid", public_query="food agricultural procurement invitation to bid",
            allowed_domains=["ungm.org"], include_public_web=True, allow_paid_integrations=False, limit=20))
        checks["notice_search"] = "partial" if search.degraded else "checked"
        urls = list(dict.fromkeys([*urls, *(r.url for r in search.results if
            urlsplit(r.url).hostname in {"www.ungm.org", "ungm.org"}
            and re.fullmatch(r"/Public/Notice/\d+", urlsplit(r.url).path))]))[:8]
    except (httpx.HTTPError, OSError, RuntimeError, ValueError):
        pass
    try:
        if urls:
            pages = fetch.fetch_batch(FetchRequest(urls=urls, discovery_only=True, allow_paid_integrations=False,
                                                  cache_preference="bypass_cache")).results
            checks["notice_pages"] = page_check(pages)
            for page in pages:
                notice = _notice(page, datetime.now(UTC))
                if notice:
                    notices.append(notice)
    except (httpx.HTTPError, OSError, RuntimeError, ValueError):
        pass
    status = ("checked" if all(s == "checked" for s in checks.values()) else
              "unavailable" if all(s == "unavailable" for s in checks.values()) else "partial")
    return {"suppliers": suppliers, "products": products, "notices": notices, "status": status, "source_checks": checks}
