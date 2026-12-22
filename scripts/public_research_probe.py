"""Read-only public sourcing probe. No database, model or paid integrations."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from app.trade_ai.ask.orchestrator import (
    _company_name_from_page,
    _public_company_identity,
)
from app.trade_ai.ask.providers import FetchProvider, SearchProvider
from app.trade_ai.ask.schemas import FetchRequest, SearchRequest
from app.trade_ai.ask.sourcing_sources import (
    company_location_excerpt,
    product_evidence,
)

# Seeds are independently found public pages, kept distinct from adapter results.
CASES = (
    ("rice_uae", "rice", "buyer", "AE", "UAE rice importers wholesalers company official website", None, (
        "https://www.shivamuniversal.com/index.html", "https://www.pavitgroup.com/")),
    ("onions_maharashtra", "onion", "supplier", "IN", "Maharashtra Nashik onion suppliers exporters official website",
     r"\b(?:Maharashtra|Nashik|Nasik|Lasalgaon|Pimpalgaon)\b", (
        "https://mjfarmfresh.com/fresh-indian-onion.html", "https://www.shreeambe.in/")),
    ("agricultural_importers_saudi", "agricultural", "buyer", "SA",
     "Saudi Arabia agricultural commodities importers grains food company official website", None, (
        "https://www.alnafeafoods.com/en/index.php", "https://saudigrain.com/")),
    ("rice_importers_netherlands", "rice", "buyer", "NL", "Netherlands rice importers Rotterdam company official website", None, (
        "https://krgasianfood.com/about-us/", "https://www.euricom.it/EN/COMPANIES/sillevoldt/")),
    ("agricultural_exporters_india", "agricultural", "supplier", "IN",
     "India agricultural products exporters grains spices pulses company official website", None, (
        "https://www.sunitaexports.com/company-facts/", "https://omshreegroup.com/")),
    ("global_food_wholesalers_distributors", "food", "supplier", None,
     "global food wholesalers distributors international food distribution company official website",
     r"\b(?:global\w*|international\w*|worldwide|countries)\b", (
        "https://www.kuhneheitz.com/", "https://www.wanis.com/international-delivery")),
)


def inspect_page(page, commodity, role, country, scope_pattern):
    url = page.final_url or page.url
    lines = [line.strip() for line in page.content.splitlines()
             if line.strip() and not line.strip().startswith(("<untrusted_external_data", "</untrusted_external_data"))] if page.ok else []
    content = "\n".join(lines)
    name = _company_name_from_page(page.metadata, url) if page.ok else ""
    identity = bool(page.ok and name.casefold() not in {"company facts", "company profile", "about us"}
                    and _public_company_identity(name, url))
    product = product_evidence(content, commodity, role) if page.ok else None
    location = company_location_excerpt(content, country, name) if page.ok else None
    scope = next((line[:320] for line in lines
                  if scope_pattern and re.search(scope_pattern, line, re.IGNORECASE)), None) if page.ok else None
    if page.ok and country is None:
        product = next((line[:320] for line in lines
                        if re.search(r"\bfood\w*\b", line, re.IGNORECASE)
                        and re.search(r"\b(?:wholesal\w*|distribut\w*)\b", line, re.IGNORECASE)), None)
    # Short source lines support manual review when the strict heuristics miss
    # evidence spread across a page. Never treat these as qualified leads.
    pattern = re.compile(r"\b(?:" + re.escape(commodity) + r"s?|India|UAE|Dubai|Sharjah|Saudi|Netherlands|Rotterdam|import\w*|export\w*|distribut\w*|wholesal\w*)\b", re.IGNORECASE)
    context = [line[:320] for line in lines if not line.startswith("<untrusted_external_data")
               and pattern.search(line)][:8]
    return {
        "url": page.url, "final_url": url, "retrieved_at": page.retrieved_at.isoformat(),
        "ok": page.ok, "http_status": page.http_status, "name_hint": name,
        "identity_heuristic": identity, "product_excerpt": product,
        "location_excerpt": location,
        "scope_excerpt": scope,
        "review_lines": context,
        "evidence_complete_heuristic": bool(identity and product and (not country or location)
                                            and (not scope_pattern or scope)),
        # Errors can contain upstream details. Retain only a coarse failure signal.
        "failure": None if page.ok else "fetch_failed_or_blocked",
    }


def run_probe():
    search = SearchProvider(timeout_seconds=8, tinyfish_mode="disabled")
    search.searxng_base_url = ""  # Do not contact an unreviewed configured service.
    fetch = FetchProvider(timeout_seconds=12, tinyfish_mode="disabled")
    report = {"started_at": datetime.now(UTC).isoformat(), "mode": "public_read_only", "cases": []}
    for key, commodity, role, country, query, scope_pattern, seeds in CASES:
        response = search.search(SearchRequest(query=query, public_query=query, country=country,
            include_public_web=True, allow_paid_integrations=False, limit=5))
        public = [r for r in response.results if r.source_provider.startswith("public_web:")]
        # Curated registry results are not company discoveries.
        urls = list(dict.fromkeys([*(r.url for r in public[:3]), *seeds]))
        pages = fetch.fetch_batch(FetchRequest(urls=urls, discovery_only=True,
            allow_paid_integrations=False, cache_preference="bypass_cache")).results
        report["cases"].append({
            "id": key, "query": query, "role": role, "country": country, "scope_pattern": scope_pattern,
            "search_provider": response.provider_used, "search_degraded": response.degraded,
            "search_errors": response.upstream_errors,
            "search_results": [{"title": r.title, "url": r.url, "provider": r.source_provider,
                                "retrieved_at": r.retrieved_at.isoformat()} for r in response.results],
            "pages": [{**inspect_page(p, commodity, role, country, scope_pattern),
                       "discovery": "seed" if p.url in seeds else "search_adapter"} for p in pages],
        })
    report["finished_at"] = datetime.now(UTC).isoformat()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run_probe()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
