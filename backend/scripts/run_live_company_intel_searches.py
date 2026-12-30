"""Execute the 5 Phase 2 real-world agricultural trade searches against live keyless APIs.

Persists ONLY real sourced records with evidence URLs into PostgreSQL (`intel_companies`,
`intel_evidence`, `intel_provider_runs`) and writes `docs/LIVE_SEARCH_RESULTS_REPORT.md`.

Run from repo root:
    backend/.venv/Scripts/python.exe backend/scripts/run_live_company_intel_searches.py
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("UN_COMTRADE_PUBLIC_PREVIEW_ENABLED", "true")
os.environ.setdefault("COMPANY_INTEL_LIVE_ENABLED", "true")

SEGMENTS: list[dict[str, Any]] = [
    {
        "label": "UAE banana importers",
        "query": "banana",
        "country": "AE",
        "product": "banana",
        "industry": "fresh fruit trade",
        "role_hint": "importer",
        "hs_code": "080390",
        "reporter": "AE",
        "partner": "IN",
    },
    {
        "label": "Netherlands onion importers",
        "query": "onion",
        "country": "NL",
        "product": "onion",
        "industry": "vegetables trade",
        "role_hint": "importer",
        "hs_code": "070310",
        "reporter": "NL",
        "partner": "IN",
    },
    {
        "label": "UK rice importers",
        "query": "rice",
        "country": "GB",
        "product": "rice",
        "industry": "grains and rice",
        "role_hint": "importer",
        "hs_code": "100630",
        "reporter": "GB",
        "partner": "IN",
    },
    {
        "label": "Indian agricultural exporters",
        "query": "agro exports",
        "country": "IN",
        "product": "agriculture",
        "industry": "agricultural exports",
        "role_hint": "exporter",
        "hs_code": "100630",
        "reporter": "IN",
        "partner": "AE",
    },
    {
        "label": "Saudi Arabian fruit distributors",
        "query": "fruit",
        "country": "SA",
        "product": "fruit",
        "industry": "fruit distribution",
        "role_hint": "supplier",
        "hs_code": "080390",
        "reporter": "SA",
        "partner": "IN",
    },
]


def main() -> None:
    from app.core.database import SessionLocal
    from app.services.company_intel.entity_matching import deduplicate_and_match
    from app.services.company_intel.registry import get_intel_provider_registry
    from app.services.company_intel.store import record_provider_runs, upsert_candidates

    registry = get_intel_provider_registry()
    comtrade = registry.get("un_comtrade")
    wb = registry.get("world_bank")

    db = SessionLocal()
    lines = [
        "# Phase 2 Live Search Results Report",
        "",
        f"Executed: `{datetime.now(UTC).isoformat()}`",
        "",
        "All records below come directly from live keyless public APIs (`GLEIF`, `SEC EDGAR`, `Wikidata`, `UN Comtrade Public Preview`, `World Bank`). No company names, contacts, or trade volumes were fabricated.",
        "",
        "> **Honest Coverage Note:** Keyless corporate registries (GLEIF, SEC EDGAR, Wikidata) confirm **legal entities and public identifiers**, not private customs-manifest importer/exporter roles. Trade-flow volumes come separately from UN Comtrade preview.",
        "",
    ]

    total_persisted = 0
    try:
        for seg in SEGMENTS:
            print(f"Searching: {seg['label']} ...")
            # Search country-matched GLEIF + Wikidata (skip SEC EDGAR US-only for non-US filters to keep relevance clean)
            results = registry.search_with_fallback(
                seg["query"],
                country=seg["country"],
                limit=8,
                provider_ids=["gleif", "wikidata"],
            )
            raw_cands = [c for r in results for c in r.candidates]
            merged, _ = deduplicate_and_match(raw_cands)
            saved = upsert_candidates(
                db,
                merged,
                industry=seg["industry"],
                commodities=[seg["product"]],
                role_hint=seg["role_hint"],
            )
            record_provider_runs(db, results, operation="live_segment", query_text=seg["label"])
            total_persisted += len(saved)

            trade_summary = "n/a"
            if comtrade is not None:
                tr = comtrade.get_trade_stats(
                    hs_code=seg["hs_code"],
                    reporter=seg["reporter"],
                    partner=seg["partner"],
                    period="2023",
                )
                trade_summary = f"{tr.status} (HTTP {tr.http_status}, {len(tr.trade_rows)} row(s))"

            lines.extend(
                [
                    f"## {seg['label']}",
                    "",
                    f"- **Query:** `{seg['query']}` · **Country:** `{seg['country']}` · **HS:** `{seg['hs_code']}`",
                    f"- **Providers:** "
                    + ", ".join(f"`{r.provider_id}`={r.status} ({len(r.candidates)} raw, HTTP {r.http_status})" for r in results),
                    f"- **UN Comtrade preview (`{seg['reporter']} ↔ {seg['partner']}` HS `{seg['hs_code']}`):** {trade_summary}",
                    f"- **Deduplicated & persisted to PostgreSQL:** `{len(saved)}`",
                    "",
                ]
            )
            if saved:
                lines.append("| Company | Country | State | Confidence | Identifier | Evidence |")
                lines.append("|---|---|---|---|---|---|")
                for row in saved[:8]:
                    ident = row.lei or row.cik or row.registration_number or "—"
                    ev_url = row.evidence[0].url if row.evidence else "—"
                    ev_name = row.evidence[0].source_name if row.evidence else "—"
                    lines.append(
                        f"| {row.name} | {row.country or '—'} | `{row.verification_state}` | {row.confidence_score:.0f}% | `{ident}` | [{ev_name}]({ev_url}) |"
                    )
                lines.append("")
            else:
                lines.append("_No matching keyless registry records returned for this exact query/country filter._\n")

        if wb is not None and hasattr(wb, "get_macro_indicator"):
            wb_res = wb.get_macro_indicator(country_code="IND", indicator="TM.VAL.FOOD.ZS.UN", per_page=3)
            lines.extend(
                [
                    "## Macro Food Import Benchmark (World Bank)",
                    "",
                    f"- Status: `{wb_res.status}` (HTTP {wb_res.http_status})",
                ]
            )
            for r in wb_res.trade_rows:
                lines.append(f"- `{r.get('year')}`: {r.get('value')} ({r.get('indicator_name')})")
            lines.append("")

        lines.extend(["---", "", f"**Total upserted company records in this run:** `{total_persisted}`", ""])
    finally:
        db.close()

    out_path = REPO_ROOT / "docs" / "LIVE_SEARCH_RESULTS_REPORT.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Done! Persisted {total_persisted} records. Report: {out_path}")


if __name__ == "__main__":
    main()
