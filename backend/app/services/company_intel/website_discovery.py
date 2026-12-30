"""Official company website discovery via free DuckDuckGo HTML search.

Strict hygiene:
- Never treats third-party directories, social profiles, or registry aggregators
  as a company's official website.
- Requires normalized name token overlap between the company name and candidate
  domain or result title.
- Validates every candidate URL against SSRF rules before returning.
"""

from __future__ import annotations

import html as html_lib
import re
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from app.security.ask_guards import SSRFBlockedError, validate_public_url

from .entity_matching import normalize_company_name

_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
_RESULT_LINK_RE = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")

BLOCKED_DIRECTORY_HOSTS = (
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "tiktok.com",
    "pinterest.com",
    "wikipedia.org",
    "wikidata.org",
    "zaubacorp.com",
    "tofler.in",
    "indiamart.com",
    "justdial.com",
    "tradeindia.com",
    "exportersindia.com",
    "indiafilings.com",
    "cleartax.in",
    "instafinancials.com",
    "allindiaitr.com",
    "companydetails.in",
    "vakilsearch.com",
    "quickcompany.in",
    "dnb.com",
    "bloomberg.com",
    "reuters.com",
    "opencorporates.com",
    "gleif.org",
    "lei-lookup.com",
    "lei.info",
    "legalentityidentifier.in",
    "companieshouse.gov.uk",
    "company-information.service.gov.uk",
    "endole.co.uk",
    "pomanda.com",
    "suite.endole.co.uk",
    "zoominfo.com",
    "rocketreach.co",
    "apollo.io",
    "crunchbase.com",
    "kompass.com",
    "yellowpages.",
    "yelp.",
    "amazon.",
    "alibaba.com",
    "made-in-china.com",
    "ebay.",
    "glassdoor.",
    "indeed.",
    "pitchbook.com",
    "craft.co",
    "owler.com",
    "drimble.nl",
    "oozo.nl",
    "bedrijvengids",
    "kvk.nl",
    "creditsafe.com",
    "northdata.",
    "handelsregister.",
    "sec.gov",
    "gov.uk",
    "data.gov.in",
    "mca.gov.in",
    "importyeti.com",
    "panjiva.com",
    "volza.com",
    "trademap.org",
    "exportgenius.in",
    "zauba.com",
    "tendata.com",
    "eximpedia.app",
    "seair.co.in",
    "cybex.in",
    "europages.",
    "freshplaza.com",
    "duckduckgo.com",
)


def is_directory_host(host: str) -> bool:
    low = (host or "").lower().removeprefix("www.")
    if not low:
        return True
    for blocked in BLOCKED_DIRECTORY_HOSTS:
        if blocked.endswith(".") or "." not in blocked:
            if blocked in low:
                return True
        elif low == blocked or low.endswith("." + blocked):
            return True
    return False


def _decode_ddg_href(raw_href: str) -> str:
    unescaped = html_lib.unescape(raw_href).strip()
    if unescaped.startswith("//"):
        unescaped = "https:" + unescaped
    parsed = urlsplit(unescaped)
    hostname = (parsed.hostname or "").lower()
    if (hostname == "duckduckgo.com" or hostname.endswith(".duckduckgo.com")) and "/l/" in parsed.path:
        qs = parse_qs(parsed.query)
        target = qs.get("uddg", [None])[0]
        if target:
            return unquote(target)
    return unescaped


def _score_domain_match(company_name: str, url: str, title: str) -> tuple[float, list[str]]:
    norm = normalize_company_name(company_name)
    tokens = [
        t for t in norm.split()
        if len(t) >= 3 and t not in {"agro", "agri", "food", "foods", "export", "exports", "import", "imports", "trading", "international", "global", "india", "company", "limited", "produce", "fresh"}
    ]
    if not tokens:
        tokens = [t for t in norm.split() if len(t) >= 3]
    if not tokens:
        return 0.0, []

    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    host_flat = re.sub(r"[^a-z0-9]", "", host.split(".")[0])
    title_low = (title or "").lower()

    domain_hits = [t for t in tokens if t in host_flat]
    title_hits = [t for t in tokens if t in title_low]
    if not domain_hits:
        return 0.0, []

    score = (len(domain_hits) / len(tokens)) * 0.7 + (len(title_hits) / len(tokens)) * 0.3
    return round(score, 3), domain_hits


def discover_official_website(
    company_name: str,
    *,
    country: str | None = None,
    min_score: float = 0.5,
    client: httpx.Client | None = None,
    sleep_seconds: float = 1.0,
) -> dict[str, Any]:
    """Search DuckDuckGo HTML for a company's official website and validate ownership."""
    query = f'"{company_name.strip()}" {country or ""} official website'.strip()
    if sleep_seconds > 0:
        time.sleep(sleep_seconds)
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
        }
        if client is not None:
            resp = client.get(_DDG_HTML_URL, params={"q": query}, headers=headers, timeout=10.0)
        else:
            with httpx.Client(follow_redirects=True, timeout=10.0) as own:
                resp = own.get(_DDG_HTML_URL, params={"q": query}, headers=headers)
        if resp.status_code != 200:
            return {"status": "unavailable", "query": query, "url": None, "reason": f"DDG HTTP {resp.status_code}"}
    except Exception as exc:
        return {"status": "unavailable", "query": query, "url": None, "reason": f"DDG error: {type(exc).__name__}"}

    best: dict[str, Any] | None = None
    for raw_href, raw_title in _RESULT_LINK_RE.findall(resp.text)[:12]:
        url = _decode_ddg_href(raw_href)
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        if is_directory_host(parsed.hostname):
            continue
        title = html_lib.unescape(_TAG_STRIP_RE.sub("", raw_title)).strip()
        score, hits = _score_domain_match(company_name, url, title)
        if score < min_score:
            continue
        try:
            validate_public_url(url)
        except SSRFBlockedError:
            continue
        origin = f"{parsed.scheme}://{parsed.netloc}"
        cand = {
            "status": "matched",
            "query": query,
            "url": origin,
            "full_match_url": url,
            "title": title[:200],
            "score": score,
            "matched_tokens": hits,
            "reason": f"Domain '{parsed.hostname}' matched distinctive token(s): {', '.join(hits)}.",
        }
        if best is None or cand["score"] > best["score"]:
            best = cand

    return best or {"status": "not_found", "query": query, "url": None, "reason": "No non-directory official domain matched."}
