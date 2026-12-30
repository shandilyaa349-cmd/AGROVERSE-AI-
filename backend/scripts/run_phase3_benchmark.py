"""Phase 3 real-world 500-candidate benchmark (up to 100 unique real records per segment).

Uses targeted B2B agricultural trade keywords in GLEIF (authoritative CC0-1.0 legal entities)
plus strict deduplication and 7-dimension verification. Never fabricates records to hit targets.

Run from repo root:
    backend/.venv/Scripts/python.exe backend/scripts/run_phase3_benchmark.py
"""

from __future__ import annotations

import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("UN_COMTRADE_PUBLIC_PREVIEW_ENABLED", "true")
os.environ.setdefault("COMPANY_INTEL_LIVE_ENABLED", "true")

BENCHMARK_SEGMENTS: list[dict[str, Any]] = [
    {
        "label": "UAE banana buyers",
        "country": "AE",
        "product": "banana",
        "industry": "fresh produce trade",
        "role_hint": "buyer",
        "hs_code": "080390",
        "keywords": ["banana", "fruits trading", "fresh produce", "foodstuff trading", "food trading"],
    },
    {
        "label": "Netherlands onion buyers",
        "country": "NL",
        "product": "onion",
        "industry": "produce & vegetables",
        "role_hint": "buyer",
        "hs_code": "070310",
        "keywords": ["onion", "vegetables", "groenten", "fresh produce", "agro trading"],
    },
    {
        "label": "UK rice buyers",
        "country": "GB",
        "product": "rice",
        "industry": "grains & rice",
        "role_hint": "buyer",
        "hs_code": "100630",
        "keywords": ["basmati", "rice trading", "rice foods", "grains", "foods ltd"],
    },
    {
        "label": "Saudi Arabian fruit distributors",
        "country": "SA",
        "product": "fruit",
        "industry": "fruit distribution",
        "role_hint": "supplier",
        "hs_code": "080390",
        "keywords": ["fruit", "fresh food", "food trading", "vegetables", "agricultural"],
    },
    {
        "label": "Indian agricultural exporters",
        "country": "IN",
        "product": "agriculture",
        "industry": "agricultural exports",
        "role_hint": "exporter",
        "hs_code": "100630",
        "keywords": ["agro exports", "agri exports", "rice exports", "spices exports", "foods exports"],
    },
]


def main() -> None:
    from app.core.database import SessionLocal
    from app.services.company_intel.entity_matching import deduplicate_and_match
    from app.services.company_intel.registry import get_intel_provider_registry
    from app.services.company_intel.store import record_provider_runs, upsert_candidates
    from app.services.company_intel.verification import evaluate_verification_dimensions

    t0 = time.perf_counter()
    registry = get_intel_provider_registry()
    gleif = registry.get("gleif")
    comtrade = registry.get("un_comtrade")
    assert gleif is not None

    db = SessionLocal()
    total_unique = 0
    total_verified_legal = 0
    tier_counts: Counter[str] = Counter()
    segment_summaries: list[str] = []

    try:
        for seg in BENCHMARK_SEGMENTS:
            print(f"Benchmarking: {seg['label']} ({seg['country']}) ...")
            collected = []
            provider_runs = []
            for kw in seg["keywords"]:
                if len(collected) >= 130:
                    break
                res = gleif.search_companies(kw, country=seg["country"], limit=25)
                provider_runs.append(res)
                collected.extend(res.candidates)

            merged, _ = deduplicate_and_match(collected)
            merged = merged[:100]
            saved = upsert_candidates(
                db,
                merged,
                industry=seg["industry"],
                commodities=[seg["product"]],
                role_hint=seg["role_hint"],
            )
            record_provider_runs(db, provider_runs, operation="phase3_benchmark", query_text=seg["label"])

            seg_tiers: Counter[str] = Counter()
            seg_verified_legal = 0
            for c in merged:
                ev = evaluate_verification_dimensions(c, target_products=[seg["product"]])
                seg_tiers[ev["classification"]] += 1
                tier_counts[ev["classification"]] += 1
                if ev["dimensions"]["legal_identity"] == "verified":
                    seg_verified_legal += 1
            total_unique += len(merged)
            total_verified_legal += seg_verified_legal

            trade_str = "n/a"
            if comtrade is not None:
                tr = comtrade.get_trade_stats(hs_code=seg["hs_code"], reporter=seg["country"], partner="IN", period="2023")
                trade_str = f"`{tr.status}` (HTTP {tr.http_status}, {len(tr.trade_rows)} rows)"

            segment_summaries.append(
                f"| {seg['label']} | `{seg['country']}` | {len(merged)} / 100 | {seg_verified_legal} | "
                f"{seg_tiers['partially_verified']} | {seg_tiers['candidate']} | {trade_str} |"
            )

        elapsed = round(time.perf_counter() - t0, 2)
        report = [
            "# Phase 3 Buyer Discovery Quality Report",
            "",
            f"Executed: `{datetime.now(UTC).isoformat()}` · Elapsed: `{elapsed}s`",
            "",
            "## Benchmark Summary (Real Sourced GLEIF Legal Entities + UN Comtrade Preview)",
            "",
            "| Segment | Country | Unique Persisted | Legal Identity Verified | `partially_verified` | `candidate` | UN Comtrade Preview |",
            "|---|---|---:|---:|---:|---:|---|",
            *segment_summaries,
            "",
            f"- **Total unique real candidates retrieved & persisted:** `{total_unique}` / `500` target",
            f"- **Total with verified legal identity (GLEIF ACTIVE + LEI):** `{total_verified_legal}`",
            f"- **Tier breakdown:** `verified_current_demand={tier_counts['verified_current_demand']}`, "
            f"`verified_business_activity={tier_counts['verified_business_activity']}`, "
            f"`partially_verified={tier_counts['partially_verified']}`, "
            f"`candidate={tier_counts['candidate']}`",
            "",
            "## Honest Data-Quality Limitations",
            "- Keyless global registries (GLEIF) confirm **legal entity identity and LEI**, NOT private customs-manifest buyer/importer volumes or confirmed purchasing emails.",
            "- Zero candidates were fabricated to pad segments below 100.",
            "- `verified_business_activity` and `verified_current_demand` intentionally remain `0` until customs/IEC/APEDA/active-RFQ evidence is attached.",
            "",
        ]
        out = REPO_ROOT / "docs" / "BUYER_DISCOVERY_QUALITY_REPORT.md"
        out.write_text("\n".join(report), encoding="utf-8")
        print(f"Done in {elapsed}s! Total unique={total_unique}, legal_verified={total_verified_legal}. Report: {out}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
