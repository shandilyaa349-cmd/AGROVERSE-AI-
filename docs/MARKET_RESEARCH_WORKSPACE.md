# Market research workspace

The Trade Intelligence page combines scoped statistics, official reference checklists, ASK research,
and an organization-owned library. Existing matching and outreach tools remain available in the
expandable section.

## India–UAE basmati example

1. Select Basmati rice, India, United Arab Emirates and HS 100630.
2. Apply filters. Load a free UN Comtrade public preview for a year if needed. Repeat for another
   year to display a comparable annual series.
3. Review the APEDA, DGFT and UAE references. Confirm current requirements with the relevant
   authorities and the port of entry.
4. Run an ASK question, review its sources and limitations, and ask a follow-up if needed.
5. Save a report to the organization library and export PDF or CSV. Open supplier search or prepare
   an RFQ using the selected scope.

HS 100630 covers milled rice more broadly than basmati. The preview contains annual export
statistics and does not establish individual supplier activity or a basmati-specific price.
Import mirror data can differ from exporter reporting. Missing observations remain missing.

## Data and security

- Preview requests use the fixed public UN Comtrade endpoint without a subscription key.
  They are explicit, limited to supported country codes and six-digit HS codes, cached per
  organization for 24 hours, and limited to six attempts per organization per hour.
- Imported observations retain source and retrieval metadata. Demo observations are excluded
  unless explicitly requested. The UI labels them when included.
- ASK uses local-only policy and the existing durable job worker. Search availability and model
  configuration affect coverage. Search snippets are labeled separately from fetched pages.
- Saved lanes, preview caches and immutable report snapshots use organization RLS. Exports
  require membership in the owning organization.
- The curated compliance references are manually reviewed starting points. They require periodic
  review and cannot establish legal compliance for a shipment.

## Local verification

Apply migration `d4e5f6a7b8c9` with the existing Alembic procedure before starting the updated API.
Run `python run_trade_workspace_local.py tests/test_market_workspace.py` from the backend virtual
environment. The runner creates and removes a uniquely named local test database on port 5439.
Run `node market-workspace-smoke.cjs` from `tests/e2e` with the frontend on port 3001 for the
intercepted mobile and desktop smoke checks.

Staging still needs authorized verification of the deployed worker, provider availability,
database grants and current source terms. No paid integration is required for the public preview.
