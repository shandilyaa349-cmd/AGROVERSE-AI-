"""Phase 2 research intelligence: intent classification, source credibility, claim verification & epistemic reporting."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlparse

SearchIntent = Literal["company_discovery", "regulation", "trade_research", "general"]
ClaimStatus = Literal["verified", "estimate", "unavailable"]
CredibilityTier = Literal[
    "official_gov",
    "international_org",
    "trade_body",
    "company_official",
    "news_trade",
    "aggregator",
    "unknown",
]

_REGULATION_RE = re.compile(
    r"\b(?:duty|duties|tariff|customs|phytosanitary|fssai|apeda|dgft|mep|"
    r"export\s+ban|import\s+rule|regulation|compliance|certificate|license|"
    r"licence|quarantine|mrl|pesticide|hsn?|hs\s*code|notification|policy|quota)\b",
    re.I,
)
_COMPANY_RE = re.compile(
    r"\b(?:buyers?|suppliers?|importers?|exporters?|manufacturers?|distributors?|"
    r"wholesalers?|fpo|mills?|traders?|compan(?:y|ies)|leads?|contacts?)\b",
    re.I,
)
_TRADE_RESEARCH_RE = re.compile(
    r"\b(?:price|prices|pricing|rate|rates|forecast|trend|market|demand|supply|"
    r"volume|statistics|report|outlook|production|harvest|crop|export\s+value|fob|cif)\b",
    re.I,
)
_ESTIMATE_HINT_RE = re.compile(
    r"\b(?:approx(?:imately)?|estimated?|around|roughly|projected?|forecast(?:ed)?|"
    r"expected?|range|indicative|preliminary|likely|may|could)\b",
    re.I,
)

_INTERNATIONAL_ORGS = (
    "fao.org",
    "un.org",
    "comtradeplus.un.org",
    "comtrade.un.org",
    "wto.org",
    "worldbank.org",
    "wits.worldbank.org",
    "trademap.org",
    "intracen.org",
    "oecd.org",
    "codexalimentarius.org",
)
_TRADE_BODIES = (
    "spicesboard.in",
    "fieo.org",
)
_NEWS_TRADE_DOMAINS = (
    "reuters.com",
    "bloomberg.com",
    "ft.com",
    "economictimes.indiatimes.com",
    "thehindubusinessline.com",
    "agrinews.com",
    "agri-pulse.com",
)
_AGGREGATORS = (
    "indiamart.com",
    "tradeindia.com",
    "exportersindia.com",
    "alibaba.com",
    "made-in-china.com",
    "globalsources.com",
    "justdial.com",
    "go4worldbusiness.com",
    "tradewheel.com",
    "volza.com",
    "panjiva.com",
    "zauba.com",
)
_TOKEN_RE = re.compile(r"[a-z0-9\u0900-\u097F]{2,}", re.I)
_STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "will", "into", "about", "more", "than", "also", "been",
    "such", "their", "they", "what", "when", "where", "which", "who",
}


@dataclass(frozen=True)
class SourceCredibility:
    domain: str
    tier: CredibilityTier
    score: float
    reason: str


@dataclass(frozen=True)
class ClaimVerification:
    claim: str
    status: ClaimStatus
    confidence: float
    matched_urls: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class EvidenceComparison:
    total_sources: int
    official_sources: int
    unique_domains: int
    distinct_numbers_found: list[str] = field(default_factory=list)
    has_potential_conflict: bool = False
    summary: str = ""


def classify_search_intent(query: str) -> SearchIntent:
    """Classify a search query so company-discovery rewrites never pollute policy/price queries."""
    text = (query or "").strip()
    if not text:
        return "general"
    has_reg = bool(_REGULATION_RE.search(text))
    has_company = bool(_COMPANY_RE.search(text))
    has_trade = bool(_TRADE_RESEARCH_RE.search(text))
    if has_reg:
        return "regulation"
    if has_trade and not has_company:
        return "trade_research"
    if has_company:
        return "company_discovery"
    return "general"


def _escape_md_label(value: str) -> str:
    return re.sub(r"[\[\]()<>\r\n]", " ", value or "").strip()


def _safe_http_url(value: str) -> str | None:
    cleaned = (value or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or any(ch in cleaned for ch in " \t\r\n()<>"):
        return None
    return cleaned


def evaluate_source_credibility(url: str, title: str = "", snippet: str = "") -> SourceCredibility:
    """Score source authority transparently from normalized domain (never spoofable titles)."""
    host = (urlparse(url).hostname or "").lower().rstrip(".").removeprefix("www.")
    if not host:
        return SourceCredibility(domain="", tier="unknown", score=0.2, reason="Missing or invalid URL host.")

    if any(host == d or host.endswith(f".{d}") for d in _INTERNATIONAL_ORGS):
        return SourceCredibility(
            domain=host,
            tier="international_org",
            score=0.95,
            reason="International intergovernmental or trade database.",
        )
    if re.search(r"\.gov(?:\.[a-z]{2})?$", host) or host.endswith(".europa.eu") or host.endswith(".nic.in"):
        return SourceCredibility(
            domain=host,
            tier="official_gov",
            score=0.94,
            reason="Official government or regulatory domain.",
        )
    if any(host == d or host.endswith(f".{d}") for d in _TRADE_BODIES):
        return SourceCredibility(
            domain=host,
            tier="trade_body",
            score=0.88,
            reason="Recognized agricultural trade board or authority.",
        )
    if any(host == d or host.endswith(f".{d}") for d in _AGGREGATORS):
        return SourceCredibility(
            domain=host,
            tier="aggregator",
            score=0.35,
            reason="Third-party B2B aggregator or listing directory; verify claims independently.",
        )
    if any(host == d or host.endswith(f".{d}") for d in _NEWS_TRADE_DOMAINS):
        return SourceCredibility(
            domain=host,
            tier="news_trade",
            score=0.72,
            reason="Recognized financial or agricultural trade publication.",
        )
    if re.search(r"\b(?:inc\.?|ltd\.?|llc|fzco|fze|dmcc|corporation|pvt\.?\s*ltd)\b", title, re.I):
        return SourceCredibility(
            domain=host,
            tier="company_official",
            score=0.55,
            reason="Self-published company website; verify claims independently.",
        )
    return SourceCredibility(
        domain=host,
        tier="unknown",
        score=0.45,
        reason="General public web source; authority not pre-verified.",
    )


def _content_tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text or "") if t.lower() not in _STOP_WORDS}


def verify_claim_to_source(claim: str, sources: list[dict[str, Any]]) -> ClaimVerification:
    """Measure claim-to-source relevance using content & numeric token overlap."""
    cleaned = (claim or "").strip()
    if not cleaned:
        return ClaimVerification(claim="", status="unavailable", confidence=0.0, reason="Empty claim.")
    claim_tokens = _content_tokens(cleaned)
    claim_nums = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", cleaned))
    if not claim_tokens or not sources:
        return ClaimVerification(
            claim=cleaned,
            status="unavailable",
            confidence=0.0,
            reason="No retrieved source evidence available to check this claim.",
        )

    matched_urls: list[str] = []
    matched_blobs: list[str] = []
    best_overlap = 0.0
    for src in sources:
        url = _safe_http_url(str(src.get("url") or ""))
        if not url:
            continue
        blob = f"{src.get('title', '')} {src.get('snippet', '')} {src.get('excerpt', '')}"
        src_tokens = _content_tokens(blob)
        if not src_tokens:
            continue
        src_nums = {n.replace(",", "") for n in re.findall(r"(?<![\d.])\d+(?:,\d{3})*(?:\.\d+)?(?![\d.])", blob)}
        claim_nums_norm = {n.replace(",", "") for n in claim_nums}
        overlap = len(claim_tokens & src_tokens) / max(len(claim_tokens), 1)
        num_ok = not claim_nums_norm or claim_nums_norm.issubset(src_nums)
        if overlap >= 0.45 and num_ok:
            matched_urls.append(url)
            matched_blobs.append(blob)
            best_overlap = max(best_overlap, overlap)

    is_estimate = bool(_ESTIMATE_HINT_RE.search(cleaned)) or any(
        _ESTIMATE_HINT_RE.search(b) for b in matched_blobs
    )
    if matched_urls:
        status: ClaimStatus = "estimate" if is_estimate else "verified"
        return ClaimVerification(
            claim=cleaned,
            status=status,
            confidence=round(min(0.95, best_overlap), 2),
            matched_urls=matched_urls[:5],
            reason=(
                "Supported by retrieved source excerpt(s) (indicative/estimated phrasing)."
                if is_estimate
                else "Supported by matching retrieved source excerpt(s)."
            ),
        )
    if is_estimate:
        return ClaimVerification(
            claim=cleaned,
            status="estimate",
            confidence=0.25,
            matched_urls=[],
            reason="Estimate language present without direct source excerpt confirmation.",
        )
    return ClaimVerification(
        claim=cleaned,
        status="unavailable",
        confidence=0.0,
        matched_urls=[],
        reason="No retrieved source excerpt matched this claim's key terms/figures.",
    )


def compare_evidence_across_sources(evidence_items: list[dict[str, Any]]) -> EvidenceComparison:
    """Compare retrieved sources for authority mix, domain diversity, and numeric divergence."""
    domains: set[str] = set()
    official_count = 0
    currency_nums: set[str] = set()
    percent_nums: set[str] = set()
    for item in evidence_items:
        url = str(item.get("url") or "")
        cred = evaluate_source_credibility(
            url,
            str(item.get("title") or ""),
            str(item.get("snippet") or item.get("excerpt") or ""),
        )
        if cred.domain:
            domains.add(cred.domain)
        if cred.tier in {"official_gov", "international_org", "trade_body"}:
            official_count += 1
        blob = f"{item.get('snippet', '')} {item.get('excerpt', '')}"
        for num in re.findall(r"(?:\$|USD|INR|₹|EUR|AED)\s*\d[\d,.]*", blob, re.I):
            currency_nums.add(num.strip())
        for pct in re.findall(r"\b\d+(?:\.\d+)?%", blob):
            percent_nums.add(pct.strip())

    sorted_nums = sorted(currency_nums | percent_nums)[:12]
    conflict = (len(currency_nums) >= 2 or len(percent_nums) >= 2) and len(domains) >= 2
    summary = (
        f"Compared {len(evidence_items)} source(s) across {len(domains)} domain(s) "
        f"({official_count} official/institutional)."
    )
    if conflict:
        summary += " Multiple distinct figures/percentages appear across sources — verify date and unit consistency."
    return EvidenceComparison(
        total_sources=len(evidence_items),
        official_sources=official_count,
        unique_domains=len(domains),
        distinct_numbers_found=sorted_nums,
        has_potential_conflict=conflict,
        summary=summary,
    )


def format_epistemic_report(
    goal: str,
    *,
    verified: list[ClaimVerification],
    estimates: list[ClaimVerification],
    unavailable: list[ClaimVerification],
    ranked_sources: list[dict[str, Any]],
) -> str:
    """Build a transparent Markdown report separating Verified, Estimates, and Unavailable claims."""
    lines = [f"## Research Report: {goal.strip()}", ""]
    lines.append("### Verified Information")
    if verified:
        for item in verified:
            cites = " ".join(f"[source]({u})" for u in item.matched_urls[:2])
            lines.append(f"- {item.claim}" + (f" ({cites})" if cites else ""))
    else:
        lines.append("- No claims passed direct source-excerpt verification.")

    lines.extend(["", "### Estimates & Market Signals"])
    if estimates:
        for item in estimates:
            lines.append(f"- {item.claim} — *{item.reason}*")
    else:
        lines.append("- No separate estimates recorded.")

    lines.extend(["", "### Unavailable / Needs Verification"])
    if unavailable:
        for item in unavailable:
            lines.append(f"- {item.claim} — *{item.reason}*")
    else:
        lines.append("- No unverified gaps flagged.")

    if ranked_sources:
        lines.extend(["", "### Sources (Ranked by Credibility)"])
        for src in ranked_sources[:10]:
            safe_url = _safe_http_url(str(src.get("url") or ""))
            if not safe_url:
                continue
            title = _escape_md_label(str(src.get("title") or safe_url))
            tier = _escape_md_label(str(src.get("credibility_tier") or "unknown"))
            score = src.get("credibility_score")
            score_label = f"{score:.2f}" if isinstance(score, (int, float)) else "n/a"
            lines.append(f"- [{title}]({safe_url}) · tier: `{tier}` (score {score_label})")
    return "\n".join(lines)
