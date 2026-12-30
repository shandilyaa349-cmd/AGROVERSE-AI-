"""Phase 6: Quarantine noise, discover real official websites via DuckDuckGo,
extract real public contacts (Homepage + Contact/About), MX-validate emails,
and check live external UNGM procurement notices synchronously.
"""

from __future__ import annotations

import os
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("COMPANY_INTEL_LIVE_ENABLED", "true")

NOISE_NAMES = frozenset(
    {
        "bananarama",
        "shire of banana",
        "the onion",
        "rice university",
        "charles m. rice",
        "onion soup interactive",
        "angers",
        "musa",
        "banana",
        "allium",
        "thrips tabaci",
        "drosophila melanogaster",
        "tephritidae",
        "fruit",
        "onion",
        "rice",
    }
)

PRIORITY_NAME_TERMS = ("exports", "export", "agro", "agri", "rice", "fruit", "produce", "spice", "grain", "foods", "trading")
BATCH_LIMIT = 60


def main() -> None:
    from app.core.database import SessionLocal
    from app.models.company_intel import IntelCompany, IntelDemandSignal, IntelEvidence
    from app.services.company_intel.adapters import PublicWebsiteMetaProvider, is_valid_public_email
    from app.services.company_intel.verification import validate_email_address
    from app.services.company_intel.website_discovery import discover_official_website

    t0 = time.perf_counter()
    db = SessionLocal()
    web_provider = PublicWebsiteMetaProvider()

    try:
        # 1. Non-destructive quarantine of confirmed Wikidata noise
        quarantined = 0
        for row in db.query(IntelCompany).all():
            if row.name.strip().lower() in NOISE_NAMES and not row.lei and not row.cik:
                row.website = None
                row.public_emails = []
                row.public_phones = []
                row.verification_state = "unavailable"
                row.role_hint = "quarantined"
                quarantined += 1
            elif row.public_emails:
                cleaned = [e for e in row.public_emails if is_valid_public_email(e)]
                if len(cleaned) != len(row.public_emails):
                    row.public_emails = cleaned
        db.commit()

        before_web = db.query(IntelCompany).filter(IntelCompany.website.isnot(None)).count()
        before_emails = sum(1 for r in db.query(IntelCompany).all() if r.public_emails)
        before_phones = sum(1 for r in db.query(IntelCompany).all() if r.public_phones)

        # 2. Prioritize 60 real LEI-verified agricultural companies (IN, GB, NL, SA, AE)
        candidates = (
            db.query(IntelCompany)
            .filter(
                IntelCompany.lei.isnot(None),
                IntelCompany.website.is_(None),
                IntelCompany.country.in_(["IN", "GB", "NL", "SA", "AE"]),
            )
            .all()
        )
        def _priority_key(r: IntelCompany) -> tuple[int, int, str]:
            nl = r.name.lower()
            hits = sum(1 for term in PRIORITY_NAME_TERMS if term in nl)
            return (-hits, 0 if r.country == "IN" else 1, r.name)

        batch = sorted(candidates, key=_priority_key)[:BATCH_LIMIT]
        print(f"Quarantined={quarantined} | Before real coverage: web={before_web}, emails={before_emails}, phones={before_phones}")
        print(f"Discovering real official websites for {len(batch)} prioritized GLEIF companies ...")

        ddg_matched = 0
        ddg_not_found = 0
        ddg_unavailable = 0
        new_websites = 0
        new_emails = 0
        new_phones = 0
        enriched_samples: list[dict] = []
        mx_checked: list[dict] = []

        for idx, row in enumerate(batch, start=1):
            found = discover_official_website(row.name, country=row.country, min_score=0.5, sleep_seconds=0.8)
            status = found.get("status")
            if status == "unavailable":
                ddg_unavailable += 1
                print(f"  [{idx}/{len(batch)}] {row.name} -> DDG unavailable: {found.get('reason')}")
                continue
            if status != "matched" or not found.get("url"):
                ddg_not_found += 1
                continue

            ddg_matched += 1
            site_url = str(found["url"])
            row.website = site_url[:500]
            new_websites += 1
            db.add(
                IntelEvidence(
                    company_id=row.id,
                    source_id="duckduckgo_official_site",
                    source_name="DuckDuckGo Official Website Discovery",
                    url=site_url[:600],
                    license_note="Public search result; verified via domain-token match.",
                    snippet=str(found.get("reason") or "")[:500],
                    state="unverified",
                )
            )

            # Extract real public contacts from Homepage + Contact/About
            c_res = web_provider.discover_public_contacts(website_url=site_url)
            got_emails: list[str] = []
            got_phones: list[str] = []
            if c_res.candidates:
                c0 = c_res.candidates[0]
                got_emails = [e for e in c0.public_emails if is_valid_public_email(e)]
                got_phones = list(c0.public_phones)
                if got_emails:
                    row.public_emails = sorted(set((row.public_emails or []) + got_emails))[:10]
                    new_emails += len(got_emails)
                    for em in got_emails[:1]:
                        mx_checked.append(validate_email_address(em, check_dns=True))
                if got_phones:
                    row.public_phones = sorted(set((row.public_phones or []) + got_phones))[:6]
                    new_phones += len(got_phones)
                for ev in c_res.evidence:
                    db.add(
                        IntelEvidence(
                            company_id=row.id,
                            source_id=ev.source_id[:48],
                            source_name=ev.source_name[:160],
                            url=ev.url[:600],
                            license_note=ev.license_note[:300],
                            snippet=ev.snippet,
                            state=ev.state,
                        )
                    )
            db.commit()
            print(f"  [{idx}/{len(batch)}] MATCH {row.name} ({row.country}) -> {site_url} | emails={len(got_emails)} phones={len(got_phones)}")
            enriched_samples.append(
                {
                    "name": row.name,
                    "country": row.country,
                    "lei": row.lei,
                    "website": site_url,
                    "emails": got_emails,
                    "phones": got_phones,
                    "reason": found.get("reason"),
                }
            )

        # 3. Synchronous external UNGM procurement notice check
        ungm_urls = (
            "https://www.ungm.org/Public/Notice/326072",
            "https://www.ungm.org/Public/Notice/325997",
            "https://www.ungm.org/Public/Notice/323633",
        )
        ungm_report_lines: list[str] = []
        external_added = 0
        now = datetime.now(UTC)
        with httpx.Client(timeout=10.0, follow_redirects=False, headers={"User-Agent": "AGROVERSE-AI/2.5"}) as hc:
            for u in ungm_urls:
                try:
                    r = hc.get(u)
                    title_m = re.search(r"<title>(.*?)</title>", r.text, re.I | re.S)
                    title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:180] if title_m else "UNGM Notice"
                    deadline_m = re.search(r"Deadline on:\s*(\d{2}-[A-Za-z]{3}-\d{4})", r.text, re.I)
                    deadline_str = deadline_m.group(1) if deadline_m else "unknown"
                    ungm_report_lines.append(f"- `{u}` → HTTP `{r.status_code}` | `{title}` | deadline=`{deadline_str}`")
                    if r.status_code == 200 and not db.query(IntelDemandSignal).filter(IntelDemandSignal.source_url == u).first():
                        is_expired = False
                        if deadline_m:
                            try:
                                d = datetime.strptime(deadline_m.group(1), "%d-%b-%Y").date()
                                is_expired = d <= now.date()
                            except ValueError:
                                pass
                        db.add(
                            IntelDemandSignal(
                                source_type="public_procurement",
                                source_name="UNGM",
                                buyer_name="UNGM Public Tender",
                                title=title,
                                deadline=deadline_str,
                                source_url=u,
                                verification_state="unavailable" if is_expired else "unverified",
                                retrieved_at=now,
                            )
                        )
                        external_added += 1
                except Exception as exc:
                    ungm_report_lines.append(f"- `{u}` → ERROR `{type(exc).__name__}`")
        db.commit()

        after_rows = db.query(IntelCompany).filter(IntelCompany.role_hint != "quarantined").all()
        after_web = sum(1 for r in after_rows if r.website)
        after_emails = sum(1 for r in after_rows if r.public_emails)
        after_phones = sum(1 for r in after_rows if r.public_phones)
        demand_by_type = Counter(s.source_type for s in db.query(IntelDemandSignal).all())
        elapsed = round(time.perf_counter() - t0, 2)
        ts = datetime.now(UTC).isoformat()

        # Reports
        (REPO_ROOT / "docs" / "PHASE_6_CONTACT_COVERAGE_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 6 — Contact Coverage Report (Before vs After Real Search)",
                    "",
                    f"Executed: `{ts}` · Elapsed: `{elapsed}s`",
                    "",
                    "| Metric | Phase 5 Clean Baseline | Phase 6 After | Net Real Gain |",
                    "|---|---:|---:|---:|",
                    f"| Active non-quarantined companies | {len(after_rows)} | {len(after_rows)} | 0 (quarantined `{quarantined}` noise rows) |",
                    f"| Real official websites | {before_web} | **{after_web}** | **+{after_web - before_web}** |",
                    f"| Companies with real public email | {before_emails} | **{after_emails}** | **+{after_emails - before_emails}** |",
                    f"| Companies with real public phone | {before_phones} | **{after_phones}** | **+{after_phones - before_phones}** |",
                    "",
                    f"- **DuckDuckGo batch:** `{len(batch)}` prioritized GLEIF companies queried",
                    f"- **Matched official domains:** `{ddg_matched}` · Not found: `{ddg_not_found}` · Unavailable/rate-limited: `{ddg_unavailable}`",
                    f"- **Total new emails extracted:** `{new_emails}` · **Total new phones extracted:** `{new_phones}`",
                    "",
                    "## Email DNS/MX Validations (`dnspython`)",
                    *([f"- `{m['email']}` → `{m['status']}` MX={m['mx_records']} (deliverability confirmed: `{m['deliverability_confirmed']}`)" for m in mx_checked[:12]] or ["- None extracted."]),
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        (REPO_ROOT / "docs" / "PHASE_6_VERIFIED_BUYER_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 6 — Real Discovered Agricultural Leads Report",
                    "",
                    f"Executed: `{ts}`",
                    "",
                    "| Company | Country | LEI | Official Website | Public Emails | Public Phones |",
                    "|---|---|---|---|---|---|",
                    *(
                        [
                            f"| {s['name']} | `{s['country']}` | `{s['lei']}` | [{s['website']}]({s['website']}) | "
                            f"{', '.join(s['emails']) or '—'} | {', '.join(s['phones']) or '—'} |"
                            for s in enriched_samples
                        ]
                        or ["| _No matches returned in this batch_ | — | — | — | — | — |"]
                    ),
                    "",
                    "> Every website was verified against company name tokens and rejected if it belonged to a third-party directory, social profile, or registry aggregator. Zero emails or phone numbers were fabricated.",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        (REPO_ROOT / "docs" / "PHASE_6_EXTERNAL_DEMAND_REPORT.md").write_text(
            "\n".join(
                [
                    "# Phase 6 — External Demand Signals Audit Report",
                    "",
                    f"Executed: `{ts}`",
                    "",
                    f"- **Demand signals by type in PostgreSQL:** `{dict(demand_by_type)}`",
                    f"- **External UNGM notices added in this run:** `{external_added}`",
                    "",
                    "## Live UNGM Notice Checks",
                    *ungm_report_lines,
                    "",
                    "> Expired or closed notices are explicitly marked `unavailable` and never presented as active buying intent.",
                    "",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        print(
            f"DONE in {elapsed}s! websites: {before_web}->{after_web}, emails: {before_emails}->{after_emails}, "
            f"phones: {before_phones}->{after_phones}, ddg_matched={ddg_matched}, ddg_unavail={ddg_unavailable}, ungm_added={external_added}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
