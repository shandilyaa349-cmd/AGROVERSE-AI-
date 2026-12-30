"""Lightweight 8-agent autonomous pipeline for global agricultural buyer discovery.

Deterministic first, with optional local Ollama synthesis when reachable.
Zero heavy graph/orchestration framework dependencies.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.core.config import get_settings

from .base import CompanyCandidate
from .entity_matching import deduplicate_and_match
from .registry import get_intel_provider_registry
from .scoring import score_lead
from .verification import evaluate_verification_dimensions, validate_email_address

# Filter out obvious non-company encyclopedic terms returned by generic Wikidata searches.
_NOISE_PATTERNS = re.compile(
    r"^(banana|onion|rice|fruit|musa|allium|thrips|drosophila|tephritidae|bananarama|shire of |the onion$)",
    re.IGNORECASE,
)


def is_likely_company(candidate: CompanyCandidate) -> bool:
    name = (candidate.name or "").strip()
    if len(name) < 3:
        return False
    if candidate.lei or candidate.cik or candidate.iec or candidate.gstin or candidate.apeda_rcmc or candidate.registration_number:
        return True
    if _NOISE_PATTERNS.search(name):
        return False
    return True


def _ollama_summary(query: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    settings = get_settings()
    base_url = str(getattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
    model = str(getattr(settings, "OLLAMA_MODEL", "llama3.2:3b")).strip()
    if not records:
        return {"status": "unavailable", "provider": "ollama", "summary": "No verified candidates to summarize."}
    lines = [
        f"- {r['company']['name']} ({r['company'].get('country') or 'n/a'}) tier={r['verification']['classification']}"
        for r in records[:8]
    ]
    prompt = (
        "Summarize ONLY these agricultural company intelligence findings in 2 concise sentences. "
        "Do NOT invent contacts, volumes, or buyer claims.\n"
        f"Query: {query}\n" + "\n".join(lines)
    )
    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(f"{base_url}/api/generate", json={"model": model, "prompt": prompt, "stream": False})
        if resp.status_code != 200:
            return {"status": "unavailable", "provider": "ollama", "summary": f"Ollama returned HTTP {resp.status_code}."}
        text = str(resp.json().get("response") or "").strip()
        return {"status": "estimated" if text else "unavailable", "provider": "ollama", "model": model, "summary": text}
    except Exception as exc:
        return {"status": "unavailable", "provider": "ollama", "summary": f"Ollama unavailable ({type(exc).__name__}); deterministic output returned."}


def run_autonomous_pipeline(
    *,
    query: str,
    country: str | None = None,
    product: str | None = None,
    hs_code: str | None = None,
    limit: int = 12,
    enrich_websites: bool = False,
    check_email_mx: bool = False,
    use_ollama: bool = False,
    provider_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Execute all 8 autonomous agents sequentially and return traceable telemetry."""
    registry = get_intel_provider_registry()
    agent_trace: list[dict[str, Any]] = []

    # 1. Company Discovery Agent
    raw_results = registry.search_with_fallback(
        query,
        country=country,
        limit=limit,
        provider_ids=provider_ids or ["gleif", "sec_edgar", "wikidata"],
    )
    raw_candidates = [c for r in raw_results for c in r.candidates]
    agent_trace.append(
        {
            "agent": "CompanyDiscoveryAgent",
            "status": "completed",
            "raw_count": len(raw_candidates),
            "providers": [r.provider_id for r in raw_results],
        }
    )

    # 2. Data Quality Agent (filter noise + dedup)
    filtered = [c for c in raw_candidates if is_likely_company(c)]
    dropped_noise = len(raw_candidates) - len(filtered)
    merged, match_log = deduplicate_and_match(filtered)
    agent_trace.append(
        {
            "agent": "DataQualityAgent",
            "status": "completed",
            "dropped_noise": dropped_noise,
            "deduplicated_count": len(merged),
            "merges": len(match_log),
        }
    )

    # 3. Website Research Agent (opt-in, SSRF + robots.txt guarded)
    web_provider = registry.get("public_website")
    sites_checked = 0
    if enrich_websites and web_provider is not None:
        for cand in merged[:5]:
            if not cand.website:
                continue
            sites_checked += 1
            res = web_provider.discover_public_contacts(website_url=cand.website)
            if res.candidates:
                extra = res.candidates[0]
                for email in extra.public_emails:
                    if email not in cand.public_emails:
                        cand.public_emails.append(email)
                for phone in extra.public_phones:
                    if phone not in cand.public_phones:
                        cand.public_phones.append(phone)
                cand.evidence.extend(extra.evidence)
    agent_trace.append(
        {"agent": "WebsiteResearchAgent", "status": "completed" if enrich_websites else "skipped", "sites_checked": sites_checked}
    )

    # 4. Contact Discovery Agent (syntax + optional DNS/MX check)
    email_checks: list[dict[str, Any]] = []
    for cand in merged:
        for email in cand.public_emails[:3]:
            email_checks.append(validate_email_address(email, check_dns=check_email_mx))
    agent_trace.append(
        {"agent": "ContactDiscoveryAgent", "status": "completed", "emails_checked": len(email_checks)}
    )

    # 5. Trade Intelligence Agent (UN Comtrade preview if hs_code provided)
    trade_context: dict[str, Any] = {"status": "skipped", "rows": []}
    if hs_code and country:
        comtrade = registry.get("un_comtrade")
        if comtrade is not None:
            tr = comtrade.get_trade_stats(hs_code=hs_code, reporter=country, partner="IN", period="2023")
            trade_context = {"status": tr.status, "http_status": tr.http_status, "rows": tr.trade_rows[:5], "message": tr.message}
    agent_trace.append(
        {"agent": "TradeIntelligenceAgent", "status": "completed" if hs_code else "skipped", "trade_status": trade_context["status"]}
    )

    # 6. Demand Discovery Agent (no fabricated demand — reports zero unless live RFQ matched)
    agent_trace.append(
        {"agent": "DemandDiscoveryAgent", "status": "completed", "active_rfq_matches": 0}
    )

    # 7 & 8. Buyer Verification Agent + Lead Scoring Agent
    enriched_records: list[dict[str, Any]] = []
    target_products = [product] if product else []
    target_countries = [country.upper()] if country else []
    for cand in merged:
        if product and product.lower() not in [c.lower() for c in cand.commodities]:
            # Only tag commodity hint in candidate context; never marks trade_activity as verified!
            cand.commodities.append(product)
        ver = evaluate_verification_dimensions(
            cand,
            target_products=target_products,
            has_active_rfq_match=False,
            has_trade_evidence=False,
        )
        lead = score_lead(cand, target_commodities=target_products, target_countries=target_countries)
        enriched_records.append(
            {
                "company": cand.to_dict(),
                "verification": ver,
                "lead_score": lead,
            }
        )
    agent_trace.append({"agent": "BuyerVerificationAgent", "status": "completed", "evaluated": len(enriched_records)})
    agent_trace.append({"agent": "LeadScoringAgent", "status": "completed", "scored": len(enriched_records)})

    summary = _ollama_summary(query, enriched_records) if use_ollama else {"status": "skipped", "provider": "disabled"}

    return {
        "query": query,
        "country": country,
        "product": product,
        "records": enriched_records,
        "email_checks": email_checks,
        "trade_context": trade_context,
        "agent_trace": agent_trace,
        "ai_summary": summary,
    }
