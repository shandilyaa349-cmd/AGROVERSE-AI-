# Global trade opportunities

## Architecture

Open Trade Intelligence → Explore global trade opportunities, or visit
`/trade-intelligence/opportunities` after signing in. The workspace uses the
existing FastAPI, PostgreSQL, ASK, provider routing and market-report services.
The API is under `/api/v1/trade-opportunities`. The new monitor migration is
`e9f0a1b2c3d4`.

The comparison reads organization-authorized aggregate observations and public,
approved marketplace listings. Private reports are saved as existing market
workspace entries. Monitors belong to one user and organization and run through
the existing local worker or scheduled tick. They use PostgreSQL row locks and
commit the observation fingerprint and in-app notification together. Failed
checks retain the previous baseline, retry with backoff and pause after three
failures. Membership and research permissions are rechecked at execution time.

## Data and source registry

| Source | Access and use | Limitations |
| --- | --- | --- |
| [UN Comtrade API](https://comtrade.un.org/en/api-docs) | Explicit public preview requests for one HS code, reporter, partner, flow and year. Requests are serialized and spaced by at least 1.1 seconds. | Preview coverage is incomplete. [Subscription terms](https://comtrade.un.org/en/subscriptions) describe separate keyed and paid access. No paid key is used here. Public preview data is not automatically licensed for redistribution. |
| [FAOSTAT API](https://www.fao.org/faostat/en/docs/redoc-static.html) | Existing reviewed import adapters can supply compatible observations. | [FAO database terms](https://www.fao.org/contact-us/terms/db-terms-of-use/) and dataset-specific terms apply. Commodity-to-HS mappings may be broader than the product. This page does not automatically pull FAOSTAT. |
| [APEDA rice export guidance](https://apeda.gov.in/Requirement_Export_Rice) | Indian rice export reference for manual review. | Guidance is not a shipment-specific clearance or an import statistic. |
| [DGFT](https://www.dgft.gov.in/) | Official policy and notification reference. | Check current notifications and classification with a qualified adviser. No automated filing. |
| [UAE legislation](https://www.uaelegislation.gov.ae/en/legislations/1161), [UK cereal imports](https://www.gov.uk/government/publications/importing-cereals/importing-cereals), [US FDA](https://www.fda.gov/importing-food-products-united-states), [Saudi SFDA](https://www.sfda.gov.sa/sites/default/files/2025-04/ConditionsRequirementsFoodClearanceE.pdf), [EU controls](https://food.ec.europa.eu/horizontal-topics/official-controls-and-enforcement/imported-products_en) | Official references checked 2026-12-18, with jurisdiction and review status shown. | These are starting points for qualified review, not definitive legal requirements. EU guidance can also require member-state checks. |
| [Natural Earth 110m](https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/) | Public-domain simplified geographic boundaries, bundled locally. | Boundaries follow the source and are illustrative. The accessible country controls are available alongside the map. |

No source automatically identifies individual buyers or confirms orders.
HS 100630 describes milled rice broadly and cannot establish basmati-specific
trade. The public preview is retrieved only after an authorized user requests
it or explicitly enables public refresh for a monitor. Each refresh uses a
single year. The UI requests the preceding year separately for growth.
Existing observations without an explicit HS version are not ranked.

## Comparison and scoring

Select up to four markets, a six-digit agricultural HS code, origin and year.
Discovery selects up to four markets with the largest recorded world-import
values in the best-covered source/dataset/version cohort for the requested
year. This is a screening tool, not a forecast. Comparison uses importer-
reported annual world imports and never adds mirrored bilateral reports.
The selected common year may be the preceding year when it offers greater
coverage. Check the year displayed in the results.

Default weights are demand 35, growth 25, relationship 20, freshness 10,
supplier coverage 5 and access 5. Users can adjust them before comparison.

- Demand is the market's reported value divided by the largest comparable
  value among selected markets, multiplied by 100.
- Growth is 50 plus half the year-over-year percentage change, clipped to
  0–100. A positive previous-year value and matching source, dataset and HS
  version are required.
- Relationship is 100 when a compatible bilateral observation exists.
  Absence is unknown.
- Freshness is 100 for observations up to two years old, 50 up to four years,
  and zero thereafter.
- Supplier coverage is 100 when an approved, non-demo listing declares the
  origin and destination. Listings do not prove available capacity.
- An owner or admin may record an organization-reviewed access assessment
  with an HTTPS source, review date and notes. Low, moderate and high
  constraints contribute 100, 50 and 0 respectively. Reviews expire after
  180 days. This is a human assessment, not a legal determination.

The score is the weighted average of known, positively weighted factors.
At least two comparable markets and three known weighted factors are required
for a score. Missing factors are shown and excluded from the denominator.
Different missing factors can affect comparability. Estimated observations
flagged by the source are excluded. When estimation status is absent it is
shown as unknown. Demo data is opt-in and labeled.

## API and permissions

- `POST /trade-opportunities/compare` accepts `hs`, `origin`, up to four
  `markets`, `year`, `include_demo` and `weights`. An empty market list
  requests discovery.
- `GET /trade-opportunities/observations` returns up to five years of
  matching annual observations for a lane, with optional flow and demo filters.
- `GET /trade-opportunities/countries` and `/guidance` return supported
  countries and scoped official references.
- `GET|PUT|DELETE /trade-opportunities/access` reads or manages scoped
  access assessments. Only workspace owners and admins may change them.
- `POST /trade-opportunities/refresh` accepts `hs`, `market`, `year` and
  optional `partner`. It only contacts the fixed public Comtrade endpoint.
  The organization limit is 12 preview attempts per hour.
- `POST /trade-opportunities/reports`, `GET /reports` and
  `GET /reports/{id}/export?format=pdf|csv` save and export comparisons.
  Exports recheck source permissions and omit unlicensed observations and
  derived scores. Source links and methodology remain available.
- `GET|POST /trade-opportunities/monitors` and
  `PATCH|DELETE /monitors/{id}` manage user-owned monitors. Patch uses
  `?status=active|paused`. Public refresh requires explicit opt-in and an
  interval of at least 24 hours. Default checks read stored observations.
- Existing market workspace endpoints save lanes and ASK reports. ASK uses
  the existing model selector, provider policies and research queue. The worker
  validates the selected lane and rechecks membership before retrieving scoped
  observations. Source links and dates are included in the answer.

Read access requires `research.read`; changes require `research.run`.
No email, external outreach, paid inference or payment is initiated by the
monitor. Public preview requests are limited and require opt-in.

## Local verification

Run the isolated database suite from the repository root

```powershell
.\backend\.venv\Scripts\python.exe scripts/run_isolated_qa.py -m pytest -q --tb=short tests/test_trade_opportunities.py tests/test_market_workspace.py
.\backend\.venv\Scripts\python.exe -m ruff check backend/app/services/trade_opportunities.py backend/app/services/trade_opportunity_monitor.py backend/app/api/v1/trade_opportunities.py
cd frontend
npm run lint
npx tsc --noEmit
```

Apply Alembic migrations to the isolated local database before starting the
backend and worker. The worker must be running for monitors. From the repository
root, run `.\scripts\start_preview.ps1` and open
`http://localhost:3001/trade-intelligence/opportunities`. The script requires
the configured local PostgreSQL tools and data directory. It reuses an existing
preview if one is already running, so restart that preview to load new code.
The map can be regenerated from Natural Earth GeoJSON with
`python scripts/build_trade_map.py path/to/ne_110m_admin_0_countries.geojson`.

Local verification passed seven isolated backend tests, targeted Ruff checks,
frontend ESLint and TypeScript, two authentication tests and the Next.js
production build. One Chromium mobile test passed with mocked API responses.
A public Comtrade preview request returned HTTP 200 for UAE annual imports in
2023. This verifies one response, not complete coverage or ongoing availability.

## Limitations and staging checks

Public preview responses can be missing, rate limited or incomplete. Source
availability and license rights require separate review before redistribution.
Existing legacy rows without a classification version require a reviewed
re-import. Market-access scores use owner/admin assessments with a source and
review date. Assessments older than 180 days are excluded. Supplier coverage
represents declared listings only.
No live buyer intent, forecast or customs decision is inferred. Check the
scheduler, source availability, RLS grants and PDF/CSV access in an authorized
staging environment before release.

