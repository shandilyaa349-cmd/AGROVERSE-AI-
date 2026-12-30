# FINAL Security Audit

- **Auth & Tenant Isolation:** All `/api/v1/company-intelligence/*` endpoints require `get_current_auth`; PostgreSQL RLS enforced on `intel_research_jobs`.
- **SSRF Protection:** `validate_public_url()` blocks loopback, metadata (`169.254.169.254`), and private IPs; redirects disabled.
- **Export Safety:** `sanitize_csv_cell()` protects CSV & Excel `.xlsx` exports from formula injection.
- **Outreach Safety:** CRM handoff creates `DISCOVERED`/`EVIDENCE_CHECKED` drafts with `opt_in_verified=false`; zero auto-send.
- **Secrets Hygiene:** All API keys default empty with `repr=False`; zero credentials committed or fabricated.
