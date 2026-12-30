# FINAL Buyer Data Quality Report

- Quarantined `15` early Wikidata noise rows non-destructively (`role_hint='quarantined'`).
- Blocked placeholder/subdomain emails (`*.wixpress.com`, `*.sentry.io`, `example@host.com`, `company.com`, `noreply@`).
- Separated retail-only shops from `bulk_candidate` / `distributor_candidate` / `exporter_candidate` via `classify_buyer_tier()`.
- Separated legal identity (`GLEIF`/`SEC`) from verified business activity and active demand (`intel_demand_signals`).
