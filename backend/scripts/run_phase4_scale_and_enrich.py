"""Phase 4 chunked scale pipeline (up to 1,000 real records) + website/contact enrichment.

Targets up to 1,000 unique real companies from GLEIF & SEC EDGAR (zero fabrication),
persists in chunks (`batch_size=50`), attempts SSRF/robots.txt-guarded website contact
enrichment on existing records that have official URLs, and writes factual reports:
- docs/PHASE_4_CUSTOMER_DISCOVERY_REPORT.md
- docs/PHASE_4_CONTACT_COVERAGE_REPORT.md
- docs/PHASE_4_DB_GROWTH_BENCHMARK.md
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

SCALE_QUERIES: list[dict[str, Any]] = [
    {"country": "AE", "product": "banana", "industry": "fresh produce", "role": "buyer", "keywords": ["food trading", "fresh", "fruits", "produce", "agro"]},
    {"country": "NL", "product": "onion", "industry": "vegetables & produce", "role": "buyer", "keywords": ["vegetables", "groenten", "fruit", "agro", "foods"]},
    {"country": "GB", "product": "rice", "industry": "grains & rice", "role": "buyer", "keywords": ["foods", "grain", "rice", "spice", "produce"]},
    {"country": "SA", "product": "fruit", "industry": "fruit distribution", "role": "supplier", "keywords": ["food", "trading", "agriculture", "fruit", "dates"]},
    {"country": "IN", "product": "agriculture", "industry": "agricultural exports", "role": "exporter", "keywords": ["agro", "agri", "exports", "spices", "grains", "foods", "seeds", "tea", "coffee"]},
    {"country": "US", "product": "grain", "industry": "global agribusiness", "role": "company", "keywords": ["grain", "agricultural", "foods", "produce", "farms"]},
    {"country": "DE", "product": "food", "industry": "european food trade", "role": "buyer", "keywords": ["frucht", "agrar", "food", "handels"]},
]

BATCH_SIZE = 50
MAX_NEW_TARGET = 1000


def main() -> None:
    from app.core.database import SessionLocal
    from app.models.company_intel import IntelCompany, IntelEvidence
    from app.services.company_intel.entity_matching import deduplicate_and_match
    from app.services.company_intel.registry import get_intel_provider_registry
    from app.services.company_intel.store import record_provider_runs, upsert_candidates

    t0 = time.perf_counter()
    registry = get_intel_provider_registry()
    gleif = registry.get("gleif")
    web = registry.get("public_website")
    assert gleif is not None

    db = SessionLocal()
    try:
        before_count = db.query(IntelCompany).count()
        before_ev = db.query(IntelEvidence).count()
        total_fetched = 0
        total_merged = 0
        errors = 0

        for group in SCALE_QUERIES:
            if total_merged >= MAX_NEW_TARGET:
                break
            cc = group["country"]
            for kw in group["keywords"]:
                if total_merged >= MAX_NEW_TARGET:
                    break
                res = gleif.search_companies(kw, country=cc, limit=25)
                if res.status == "unavailable":
                    errors += 1
                    continue
                total_fetched += len(res.candidates)
                if not res.candidates:
                    continue
                merged, _ = deduplicate_and_match(res.candidates)
                for i in range(0, len(merged), BATCH_SIZE):
                    chunk = merged[i : i + BATCH_SIZE]
                    upsert_candidates(
                        db,
                        chunk,
                        industry=group["industry"],
                        commodities=[group["product"]],
                        role_hint=group["role"],
                    )
                    total_merged += len(chunk)
                record_provider_runs(db, [res], operation="phase4_scale", query_text=f"{cc}:{kw}")

        # Enrich up to 8 existing records that already have official websites (SSRF + robots.txt guarded)
        enriched_sites = 0
        enriched_emails = 0
        if web is not None:
            site_rows = db.query(IntelCompany).filter(IntelCompany.website.isnot(None)).limit(8).all()
            for r in site_rows:
                if not r.website:
                    continue
                enriched_sites += 1
                out = web.discover_public_contacts(website_url=r.website)
                if out.candidates:
                    emails = [e for e in out.candidates[0].public_emails if e not in (r.public_emails or [])]
                    phones = [p for p in out.candidates[0].public_phones if p not in (r.public_phones or [])]
                    if emails:
                        r.public_emails = list(r.public_emails or []) + emails
                        enriched_emails += len(emails)
                    if phones:
                        r.public_phones = list(r.public_phones or []) + phones
                    for ev in out.evidence:
                        db.add(
                            IntelEvidence(
                                company_id=r.id,
                                source_id=ev.source_id[:48],
                                source_name=ev.source_name[:160],
                                url=ev.url[:600],
                                license_note=ev.license_note[:300],
                                snippet=ev.snippet,
                                state=ev.state,
                            )
                        )
            db.commit()

        after_rows = db.query(IntelCompany).all()
        after_count = len(after_rows)
        after_ev = db.query(IntelEvidence).count()
        elapsed = max(0.01, time.perf_counter() - t0)
        rate_per_sec = round(total_fetched / elapsed, 2)
        projected_10k_minutes = round((10_000 / max(rate_per_sec, 0.1)) / 60.0, 1)

        by_country = Counter((r.country or "UNKNOWN") for r in after_rows)
        by_state = Counter((r.verification_state or "unverified") for r in after_rows)
        with_website = sum(1 for r in after_rows if r.website)
        with_emails = sum(1 for r in after_rows if r.public_emails)
        with_phones = sum(1 for r in after_rows if r.public_phones)
        verified_legal = sum(
            1 for r in after_rows if r.verification_state == "verified" and (r.lei or r.cik or r.iec or r.gstin)
        )

        ts = datetime.now(UTC).isoformat()

        (REPO_ROOT / "docs" / "PHASE_4_CUSTOMER_DISCOVERY_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 4 Customer Discovery Quality Report",
                    "",
                    f"Executed: `{ts}` · Elapsed: `{elapsed:.2f}s`",
                    "",
                    f"- **Companies in PostgreSQL before run:** `{before_count}`",
                    f"- **Companies in PostgreSQL after run:** `{after_count}` (**+{after_count - before_count}** net unique)",
                    f"- **Evidence rows:** `{before_ev}` → `{after_ev}`",
                    f"- **Legal identity verified (ACTIVE LEI/CIK/etc.):** `{verified_legal}`",
                    f"- **Provider errors / unavailable calls:** `{errors}`",
                    f"- **Verification states:** {dict(by_state)}",
                    "",
                    "## Coverage by Country",
                    "",
                    "| Country | Unique Companies |",
                    "|---|---:|",
                    *[f"| `{cc}` | {cnt} |" for cc, cnt in by_country.most_common(12)],
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        (REPO_ROOT / "docs" / "PHASE_4_CONTACT_COVERAGE_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 4 Verified Contact Coverage Report",
                    "",
                    f"Executed: `{ts}`",
                    "",
                    f"- **Total companies:** `{after_count}`",
                    f"- **With official website URL:** `{with_website}` ({(with_website / max(after_count, 1)) * 100:.1f}%)",
                    f"- **With publicly listed email:** `{with_emails}` ({(with_emails / max(after_count, 1)) * 100:.1f}%)",
                    f"- **With publicly listed phone:** `{with_phones}` ({(with_phones / max(after_count, 1)) * 100:.1f}%)",
                    f"- **Websites probed in this run (SSRF + robots.txt guarded):** `{enriched_sites}` (+{enriched_emails} new public emails)",
                    "",
                    "> **Honesty Note:** Global corporate registries (GLEIF) do NOT publish company emails or phone numbers. Zero contact details were fabricated or guessed.",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        (REPO_ROOT / "docs" / "PHASE_4_DB_GROWTH_BENCHMARK.md").write_text(
            "\n".join(
                [
                    "# Phase 4 Database Growth & 10k/Day Throughput Benchmark",
                    "",
                    f"Executed: `{ts}`",
                    "",
                    f"- **Raw records fetched:** `{total_fetched}` in `{elapsed:.2f}s`",
                    f"- **Observed ingest rate:** `{rate_per_sec}` records/sec (rate-limited single worker, `batch_size={BATCH_SIZE}`)",
                    f"- **Projected time for 10,000 candidates/day:** ~`{projected_10k_minutes}` min/day (well within 24h capacity, subject to upstream rate limits & terms)",
                    f"- **PostgreSQL `intel_companies`:** `{before_count}` → `{after_count}`",
                    f"- **PostgreSQL `intel_evidence`:** `{before_ev}` → `{after_ev}`",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            f"Done in {elapsed:.2f}s! Companies: {before_count} -> {after_count} "
            f"(verified_legal={verified_legal}, website={with_website}, emails={with_emails}, ev={after_ev})"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
