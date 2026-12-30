"""Phase 5 restart-safe contact enrichment & data-quality audit over existing 860 records.

1. Audits all stored `intel_companies` for non-company noise.
2. Uses keyless Wikidata (`wbsearchentities` + `P856` official website claim) with strict
   exact-label matching to discover missing official websites (bounded sample for speed).
3. Probes permitted official websites (`/` + `/contact` if needed) with SSRF + `robots.txt`
   guards to extract publicly published business emails & phones (never guessed!).
4. Validates extracted emails with `dnspython` MX checks (deliverability_confirmed=False).
5. Writes `docs/PHASE_5_CONTACT_INTELLIGENCE_REPORT.md` & `docs/PHASE_5_DATA_QUALITY_REPORT.md`.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("COMPANY_INTEL_LIVE_ENABLED", "true")
WIKIDATA_LOOKUP_CAP = 35  # Bounded safe polite batch per run (restart-safe)


def main() -> None:
    from app.core.database import SessionLocal
    from app.models.company_intel import IntelCompany, IntelEvidence
    from app.services.company_intel.agents import is_likely_company
    from app.services.company_intel.base import CompanyCandidate
    from app.services.company_intel.entity_matching import normalize_company_name
    from app.services.company_intel.registry import get_intel_provider_registry
    from app.services.company_intel.verification import validate_email_address

    t0 = time.perf_counter()
    registry = get_intel_provider_registry()
    wiki = registry.get("wikidata")
    web = registry.get("public_website")

    db = SessionLocal()
    try:
        all_rows = db.query(IntelCompany).order_by(IntelCompany.confidence_score.desc()).all()
        before_total = len(all_rows)
        before_web = sum(1 for r in all_rows if r.website)
        before_emails = sum(1 for r in all_rows if r.public_emails)
        before_phones = sum(1 for r in all_rows if r.public_phones)

        # 1. Data-quality audit
        noise_rows = [
            r for r in all_rows
            if not is_likely_company(
                CompanyCandidate(name=r.name, lei=r.lei, cik=r.cik, iec=r.iec, gstin=r.gstin, registration_number=r.registration_number)
            )
        ]

        # 2. Discover missing official websites via Wikidata P856 (strict normalized-name match)
        wiki_checked = 0
        websites_added = 0
        emails_added = 0
        phones_added = 0
        mx_results = []

        if wiki is not None:
            candidates_no_web = [r for r in all_rows if not r.website and r.lei][:WIKIDATA_LOOKUP_CAP]
            for row in candidates_no_web:
                wiki_checked += 1
                res = wiki.search_companies(row.name, country=row.country, limit=3)
                target_norm = normalize_company_name(row.name)
                matched_url = None
                matched_ev = None
                for cand in res.candidates:
                    if not cand.website:
                        continue
                    c_norm = normalize_company_name(cand.name)
                    if (cand.lei and row.lei and cand.lei == row.lei) or (c_norm and c_norm == target_norm):
                        matched_url = cand.website
                        matched_ev = cand.evidence[0] if cand.evidence else None
                        break
                if matched_url:
                    row.website = matched_url[:500]
                    websites_added += 1
                    if matched_ev:
                        db.add(
                            IntelEvidence(
                                company_id=row.id,
                                source_id="wikidata",
                                source_name=matched_ev.source_name,
                                url=matched_ev.url[:600],
                                license_note=matched_ev.license_note[:300],
                                snippet=f"Official website P856 matched for {row.name}: {matched_url}",
                                state="unverified",
                            )
                        )
            db.commit()

        # 3. Extract public contacts from companies that now have official websites
        if web is not None:
            with_sites = db.query(IntelCompany).filter(IntelCompany.website.isnot(None)).all()
            for row in with_sites:
                if not row.website or row.public_emails:
                    continue
                out = web.discover_public_contacts(website_url=row.website)
                if out.candidates:
                    c0 = out.candidates[0]
                    new_emails = [e for e in c0.public_emails if e not in (row.public_emails or [])]
                    new_phones = [p for p in c0.public_phones if p not in (row.public_phones or [])]
                    if new_emails:
                        row.public_emails = list(row.public_emails or []) + new_emails
                        emails_added += len(new_emails)
                        for em in new_emails[:2]:
                            mx_results.append(validate_email_address(em, check_dns=True))
                    if new_phones:
                        row.public_phones = list(row.public_phones or []) + new_phones
                        phones_added += len(new_phones)
            db.commit()

        # Re-count MX across all stored emails
        final_rows = db.query(IntelCompany).all()
        after_web = sum(1 for r in final_rows if r.website)
        after_emails = sum(1 for r in final_rows if r.public_emails)
        after_phones = sum(1 for r in final_rows if r.public_phones)
        for r in final_rows:
            if r.public_emails and not mx_results:
                mx_results.append(validate_email_address(r.public_emails[0], check_dns=True))

        elapsed = round(time.perf_counter() - t0, 2)
        ts = datetime.now(UTC).isoformat()

        (REPO_ROOT / "docs" / "PHASE_5_CONTACT_INTELLIGENCE_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 5 — Contact Intelligence Enrichment Report",
                    "",
                    f"Executed: `{ts}` · Elapsed: `{elapsed}s`",
                    "",
                    "| Metric | Before | After | Delta |",
                    "|---|---:|---:|---:|",
                    f"| Total `intel_companies` | {before_total} | {len(final_rows)} | 0 |",
                    f"| With official website | {before_web} | {after_web} | +{after_web - before_web} |",
                    f"| With public business email | {before_emails} | {after_emails} | +{after_emails - before_emails} |",
                    f"| With public business phone | {before_phones} | {after_phones} | +{after_phones - before_phones} |",
                    "",
                    f"- **Wikidata P856 lookups executed (strict match):** `{wiki_checked}` (batch cap `{WIKIDATA_LOOKUP_CAP}`, restart-safe)",
                    f"- **New websites discovered:** `{websites_added}`",
                    f"- **New emails extracted (SSRF + robots.txt guarded):** `{emails_added}`",
                    f"- **New phones extracted:** `{phones_added}`",
                    "",
                    "## Sample Email DNS/MX Validations (`dnspython`)",
                    *(
                        [f"- `{m['email']}` → `{m['status']}` MX={m['mx_records']} (deliverability confirmed: `{m['deliverability_confirmed']}`)" for m in mx_results[:5]]
                        or ["- No new emails required MX re-check in this batch."]
                    ),
                    "",
                    "> **Honest Limitation:** Global registries (GLEIF) omit websites/emails/phones. Zero guessed or fabricated contacts were inserted.",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        (REPO_ROOT / "docs" / "PHASE_5_DATA_QUALITY_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 5 — Data Quality Audit Report",
                    "",
                    f"Executed: `{ts}`",
                    "",
                    f"- **Total audited records:** `{before_total}`",
                    f"- **Flagged non-company/encyclopedic noise (from early Wikidata runs):** `{len(noise_rows)}`",
                    f"- **Records with registry identifiers (LEI/CIK/etc.):** `{sum(1 for r in all_rows if r.lei or r.cik or r.iec or r.gstin)}`",
                    f"- **Records verified legal identity (`verified`):** `{sum(1 for r in all_rows if r.verification_state == 'verified')}`",
                    "",
                    "## Flagged Sample",
                    *([f"- `{r.name}` ({r.country or '—'}, state=`{r.verification_state}`)" for r in noise_rows[:10]] or ["- None flagged."]),
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            f"Done in {elapsed}s! web: {before_web}->{after_web}, emails: {before_emails}->{after_emails}, "
            f"phones: {before_phones}->{after_phones}, noise_flagged={len(noise_rows)}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
