"""Shared autonomous pipeline for global agricultural buyer discovery.

Deterministic first, with optional local Ollama synthesis when reachable.
Zero heavy graph/orchestration framework dependencies.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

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


def default_trade_period() -> str:
    """Return latest likely published annual trade period instead of a hardcoded year."""
    return str(datetime.now(UTC).year - 1)


def summarize_candidates_with_ollama(query: str, records: list[dict[str, Any]], *, timeout: float = 8.0) -> dict[str, Any]:
    """Single shared Ollama grounded summarization helper used by both pipeline and durable queue."""
    settings = get_settings()
    base_url = str(getattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
    model = str(getattr(settings, "OLLAMA_MODEL", "llama3.2:3b")).strip()
    if not records:
        return {
            "status": "unavailable",
            "provider": "ollama",
            "model": model,
            "summary": "No grounded external candidates found to summarize.",
        }
    lines: list[str] = []
    for r in records[:8]:
        if "company" in r and isinstance(r["company"], dict):
            comp = r["company"]
            name = comp.get("name", "unknown")
            country = comp.get("country") or "n/a"
            tier = (r.get("verification") or {}).get("classification", comp.get("verification_state", "unverified"))
            lines.append(f"- {name} ({country}) tier={tier}")
        else:
            name = r.get("name", "unknown")
            country = r.get("country") or "n/a"
            state = r.get("verification_state", "unverified")
            conf = r.get("confidence_score", 0)
            lines.append(f"- {name} ({country}) state={state} confidence={conf}")
    prompt = (
        "Summarize ONLY these grounded agricultural company intelligence findings in 2 concise sentences. "
        "Do NOT invent emails, phone numbers, trade volumes, or buyer claims not listed.\n"
        f"Query: {query}\n" + "\n".join(lines)
    )
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(f"{base_url}/api/generate", json={"model": model, "prompt": prompt, "stream": False})
        if resp.status_code != 200:
            return {
                "status": "unavailable",
                "provider": "ollama",
                "model": model,
                "summary": f"Ollama returned HTTP {resp.status_code}.",
            }
        text = str(resp.json().get("response") or "").strip()
        return {
            "status": "estimated" if text else "unavailable",
            "provider": "ollama",
            "model": model,
            "summary": text or "Empty Ollama response.",
        }
    except Exception as exc:
        return {
            "status": "unavailable",
            "provider": "ollama",
            "model": model,
            "summary": f"Ollama unavailable ({type(exc).__name__}); deterministic evidence returned.",
        }


def _is_signal_expired(deadline: str | None, expires_at: datetime | None, now: datetime) -> bool:
    if expires_at is not None:
        exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)
        if exp < now:
            return True
    if deadline:
        try:
            dt = datetime.fromisoformat(str(deadline).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            if dt < now:
                return True
        except ValueError:
            pass
    return False


def _load_authorized_active_signals(
    db: Session | None,
    *,
    org_id: str | None = None,
    product: str | None = None,
    country: str | None = None,
    limit: int = 200,
) -> tuple[list[dict[str, Any]], str]:
    """Load non-expired public or tenant-private demand signals safely."""
    if db is None:
        return [], "unavailable"
    try:
        from app.models.company_intel import IntelDemandSignal

        now = datetime.now(UTC)
        if org_id:
            scope_filter = or_(
                IntelDemandSignal.visibility == "public",
                and_(IntelDemandSignal.visibility == "private", IntelDemandSignal.org_id == str(org_id)),
            )
        else:
            scope_filter = IntelDemandSignal.visibility == "public"

        q = db.query(IntelDemandSignal).filter(
            scope_filter,
            IntelDemandSignal.verification_state != "unavailable",
        )
        if product and product.strip():
            prod = product.strip()
            q = q.filter(
                or_(
                    IntelDemandSignal.product.ilike(f"%{prod}%"),
                    IntelDemandSignal.title.ilike(f"%{prod}%"),
                )
            )
        if country and country.strip():
            q = q.filter(IntelDemandSignal.destination_country == country.strip().upper())
        rows = q.order_by(IntelDemandSignal.retrieved_at.desc()).limit(limit).all()
        active: list[dict[str, Any]] = []
        for r in rows:
            if _is_signal_expired(r.deadline, r.expires_at, now):
                continue
            active.append(
                {
                    "id": str(r.id),
                    "source_type": r.source_type,
                    "source_name": r.source_name,
                    "buyer_name": r.buyer_name,
                    "title": r.title,
                    "product": r.product,
                    "destination_country": r.destination_country,
                    "deadline": r.deadline,
                    "source_url": r.source_url,
                    "verification_state": r.verification_state,
                    "visibility": r.visibility,
                }
            )
        return active, "completed"
    except Exception:
        return [], "unavailable"


def _match_demand_for_candidate(
    cand: CompanyCandidate,
    active_signals: list[dict[str, Any]],
    *,
    requested_product: str | None = None,
) -> list[dict[str, Any]]:
    if not active_signals:
        return []
    cand_name_low = (cand.name or "").strip().lower()
    cand_country = (cand.country or "").strip().upper()
    _ = requested_product  # Query hint alone MUST NEVER match an unrelated company to a demand signal.
    cand_comms = {c.strip().lower() for c in cand.commodities if c.strip()}
    ev_text = " ".join(ev.snippet.lower() for ev in cand.evidence)
    matched: list[dict[str, Any]] = []
    for sig in active_signals:
        buyer_low = (sig.get("buyer_name") or "").strip().lower()
        sig_country = (sig.get("destination_country") or "").strip().upper()
        sig_prod = (sig.get("product") or "").strip().lower()
        buyer_hit = bool(buyer_low and cand_name_low and (buyer_low in cand_name_low or cand_name_low in buyer_low))
        product_hit = bool(sig_prod and (sig_prod in cand_comms or sig_prod in ev_text))
        geo_hit = bool(cand_country and sig_country and cand_country == sig_country)
        if buyer_hit or (product_hit and geo_hit):
            matched.append(
                {
                    "signal_id": sig["id"],
                    "source_name": sig["source_name"],
                    "source_url": sig["source_url"],
                    "title": sig["title"],
                    "deadline": sig["deadline"],
                    "match_reason": "buyer_entity_match" if buyer_hit else "product_and_destination_match",
                }
            )
    return matched[:5]


def run_autonomous_pipeline(
    *,
    query: str,
    country: str | None = None,
    product: str | None = None,
    hs_code: str | None = None,
    trade_period: str | None = None,
    limit: int = 12,
    enrich_websites: bool = False,
    check_email_mx: bool = False,
    use_ollama: bool = False,
    provider_ids: list[str] | None = None,
    db: Session | None = None,
    org_id: str | None = None,
    registry: Any | None = None,
) -> dict[str, Any]:
    """Execute the shared 8-stage discovery, verification, demand, trade, and scoring pipeline."""
    active_registry = registry if registry is not None else get_intel_provider_registry()
    agent_trace: list[dict[str, Any]] = []

    # 1. Company Discovery Stage
    raw_results = active_registry.search_with_fallback(
        query,
        country=country,
        limit=limit,
        provider_ids=provider_ids or ["gleif", "sec_edgar", "wikidata"],
    )
    raw_candidates = [c for r in raw_results for c in r.candidates]
    any_ok = any(r.status != "unavailable" for r in raw_results)
    agent_trace.append(
        {
            "agent": "CompanyDiscoveryAgent",
            "status": "completed" if any_ok else "unavailable",
            "raw_count": len(raw_candidates),
            "providers": [r.provider_id for r in raw_results],
        }
    )

    # 2. Data Quality Stage (filter noise + dedup)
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

    # 3. Website Research Stage (opt-in, SSRF + robots.txt guarded)
    web_provider = active_registry.get("public_website")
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

    # 4. Contact Discovery Stage (syntax + optional DNS/MX check; never claims deliverability)
    email_checks: list[dict[str, Any]] = []
    for cand in merged:
        for email in cand.public_emails[:3]:
            email_checks.append(validate_email_address(email, check_dns=check_email_mx))
    agent_trace.append(
        {"agent": "ContactDiscoveryAgent", "status": "completed", "emails_checked": len(email_checks)}
    )

    # 5. Trade Intelligence Stage (macro country+HS market context; NOT company-level evidence)
    trade_context: dict[str, Any] = {
        "status": "skipped",
        "scope": "macro_market_context",
        "company_specific": False,
        "period": None,
        "rows": [],
    }
    has_trade_rows = False
    if hs_code and country:
        period = (trade_period or default_trade_period()).strip()
        comtrade = active_registry.get("un_comtrade")
        if comtrade is not None:
            tr = comtrade.get_trade_stats(hs_code=hs_code, reporter=country, partner="IN", period=period)
            has_trade_rows = bool(tr.trade_rows)
            trade_context = {
                "status": tr.status,
                "scope": "macro_market_context",
                "company_specific": False,
                "period": period,
                "http_status": tr.http_status,
                "rows": tr.trade_rows[:5],
                "message": tr.message,
            }
    agent_trace.append(
        {
            "agent": "TradeIntelligenceAgent",
            "status": "completed" if hs_code else "skipped",
            "trade_status": trade_context["status"],
            "scope": "macro_market_context",
            "has_macro_trade_rows": has_trade_rows,
        }
    )

    # 6. Demand Discovery Stage (matches authorized active public/tenant demand signals)
    active_signals, demand_status = _load_authorized_active_signals(
        db,
        org_id=org_id,
        product=product,
        country=country,
    )
    total_rfq_matches = 0

    # 7 & 8. Buyer Verification + Lead Scoring Stages
    # NEVER mutate cand.commodities with caller-requested `product` query hint!
    # NEVER promote macro country+HS trade rows to company-specific trade evidence!
    _COMPANY_TRADE_SOURCE_IDS = frozenset(
        {"customs", "shipment", "bill_of_lading", "importyeti", "panjiva", "dgft_iec", "icegate"}
    )
    enriched_records: list[dict[str, Any]] = []
    target_products = [product] if product else []
    target_countries = [country.upper()] if country else []
    for cand in merged:
        demand_matches = _match_demand_for_candidate(cand, active_signals, requested_product=product)
        if demand_matches:
            total_rfq_matches += len(demand_matches)
        has_company_trade_evidence = any(
            ev.source_id.strip().lower() in _COMPANY_TRADE_SOURCE_IDS and ev.state == "verified"
            for ev in cand.evidence
        )
        ver = evaluate_verification_dimensions(
            cand,
            target_products=target_products,
            has_active_rfq_match=bool(demand_matches),
            has_trade_evidence=has_company_trade_evidence,
        )
        lead = score_lead(cand, target_commodities=target_products, target_countries=target_countries)
        enriched_records.append(
            {
                "company": cand.to_dict(),
                "requested_commodities": list(target_products),
                "demand_matches": demand_matches,
                "verification": ver,
                "lead_score": lead,
            }
        )
    agent_trace.append(
        {
            "agent": "DemandDiscoveryAgent",
            "status": demand_status,
            "active_rfq_matches": total_rfq_matches,
            "signals_scanned": len(active_signals),
        }
    )
    agent_trace.append({"agent": "BuyerVerificationAgent", "status": "completed", "evaluated": len(enriched_records)})
    agent_trace.append({"agent": "LeadScoringAgent", "status": "completed", "scored": len(enriched_records)})

    summary = (
        summarize_candidates_with_ollama(query, enriched_records)
        if use_ollama
        else {"status": "skipped", "provider": "disabled"}
    )

    return {
        "query": query,
        "country": country,
        "product": product,
        "requested_commodities": list(target_products),
        "records": enriched_records,
        "email_checks": email_checks,
        "trade_context": trade_context,
        "provider_results": [
            {
                "provider_id": r.provider_id,
                "status": r.status,
                "candidate_count": len(r.candidates),
                "message": r.message,
                "from_cache": r.from_cache,
                "http_status": r.http_status,
                "elapsed_ms": round(r.elapsed_ms, 2),
            }
            for r in raw_results
        ],
        "agent_trace": agent_trace,
        "ai_summary": summary,
    }
