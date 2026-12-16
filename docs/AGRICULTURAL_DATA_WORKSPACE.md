# Agricultural data workspace

Open `/trade-intelligence/data` after signing in. The existing trade intelligence page remains the place to save lanes and research reports. The data workspace links to ASK with a draft question. ASK adds matching stored observations with their sources and dates to market-data answers.

## Data flow

1. The catalog contains editorial commodity names, categories, varieties, suggested HS codes and a classification version. A `review` classification can cover a broader group than the named variety. Confirm the exact national tariff code before use.
2. An administrator reviews rights and submits an import. The PostgreSQL queue records the actor, attempts, status and results. The existing ASK worker and local monitor scheduler process due jobs. Interrupted claims can be reclaimed after the lease expires, with three attempts and a delay between failures.
3. Imports validate records and retain source, dataset, retrieval date and terms. Price identity includes organization, source, dataset, commodity, market, currency, unit, kind and observation date. Corrections retain previous snapshots. Large changes and older observations are flagged for review.
4. Queries use organization scope and PostgreSQL RLS. Public aggregate observations are visible to signed-in users. Private prices remain in the importing organization. Demo records are excluded by default.
5. Price alerts compare the latest two reported observations within the same series. They create deduplicated in-app workspace events after imports. External notifications are disabled. Pausing or deleting an alert does not alter observations.

## Schema

| Table | Purpose |
| --- | --- |
| `agri_commodities` | Shared catalog and classification references |
| `trade_observations` | Existing aggregate trade data with source provenance and bounded correction history in the raw payload |
| `market_prices` | Public or organization-scoped reported prices and estimates |
| `market_price_revisions` | Previous price snapshots |
| `agri_data_import_jobs` | Durable imports, schedules, attempts and outcomes |
| `market_price_alert_rules`, `market_price_alert_events` | User-scoped thresholds and deduplicated events |

Price exports include only records explicitly marked `export_allowed` by the reviewing administrator. Review the applicable rights before enabling export. A `needs_correction` price is excluded from the normal views and ASK. Reported and estimated prices remain separate. Charts compare the same source, market, unit, currency and observation kind. Missing values remain missing.

## Sources and access review

Reviewed public documentation on 2026-12-16. Availability, terms and quotas can change. The application does not grant rights to third-party data. A local, unauthenticated public Comtrade preview request for India–UAE HS 100630 (2023) returned one matching row on that date. This checks the preview connection only.

| Source | Access and scope | Restrictions and limitations |
| --- | --- | --- |
| [UN Comtrade](https://comtrade.un.org/en/) | Annual public preview for supported country pairs and six-digit HS codes; import or export flow | Reporter-dependent updates. Subscription keys and higher limits are separate. Review the [license](https://comtrade.un.org/en/) before reuse. Preview is bounded and may return no data. |
| [FAOSTAT](https://www.fao.org/faostat/en/) | Bulk datasets and [documented API](https://www.fao.org/faostat/en/docs/redoc-static.html); reviewed manual TM import | FAO item codes differ from HS. The [detailed trade matrix](https://data.fao.org/catalog/dataset/955a7b61-ce56-4a04-adf5-61a3012eec84) lists tonnes and thousands of USD, with CC BY 4.0 attribution. API documentation specifies bearer authentication. No live FAO API connection is enabled. |
| [APEDA](https://agriexchange.apeda.gov.in/) | India agricultural trade reports and references | Report-dependent updates. [Disclaimer](https://agriexchange.apeda.gov.in/Home/Disclaimer) notes third-party rights and possible commercial restrictions. No public API assumed. |
| [DGFT](https://www.dgft.gov.in/) | Policy notices and ITC(HS) schedules | Updates on notification. Policy guidance requires manual review. No data API assumed. |
| [AGMARKNET / OGD](https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi) | Daily Indian wholesale market data where reported. Configured OGD resource API or permitted file import | API key and resource-specific limits. Review the [OGD terms](https://data.gov.in/terms-of-use) and resource license. Adapter reads at most 500 records per run. |
| [UAE government](https://u.ae/) | Official destination information and authority references | Authority-specific publication and reuse terms. No unified API assumed. |

## Ingestion and review

Administrators can queue reviewed price JSON, a scoped Comtrade preview, a reviewed FAOSTAT TM file, or a configured AGMARKNET resource. The OGD adapter requires server-side `AGMARKNET_OGD_API_KEY` and `AGMARKNET_OGD_RESOURCE_ID`. Never put keys in browser configuration or source URLs. Configure the resource only after checking its schema, units and rights. An optional daily schedule can be paused. Failed jobs can be retried by an administrator. The worker rechecks the initiating administrator's membership before execution.

Price records require `commodity_slug`, ISO country, market, `observed_on`, positive `price`, ISO currency, `unit` (`kg`, `tonne` or `quintal`), `kind` (`reported` or `estimate`), `source_id`, `dataset_id`, HTTPS `source_url` and `license_terms`. Set `is_demo` for synthetic records using the `synthetic` source. `export_allowed` defaults to false. Source hosts must match the registry. Source URLs must omit credentials and query strings.

FAOSTAT manual imports require an explicitly reviewed item-to-HS mapping. Supply TM rows with `Item Code`, `Reporter Countries`, `Partner Countries`, `Year`, `Element`, `Unit` and `Value`. Supported elements are export/import quantity in tonnes and export/import value in 1000 USD. Values are converted to USD. Unsupported countries, elements, units or duplicate elements fail the import. The mapping is an administrator assertion and needs independent review.

Quality flags include observations older than 30 days at import and changes of at least 50% from the preceding comparable observation. Current staleness is also calculated when reading. Administrators can accept or mark flagged prices for correction with a reason. Correction review does not edit the source record. Resubmit the corrected record to create a revision.

## API

All paths below follow `/api/v1`. Catalog and source registry are public. Other reads require authentication. Imports and review require an administrator.

| Method and path | Purpose |
| --- | --- |
| `GET /agri-data/catalog` | Search and paginate by name, slug, HS and category |
| `GET /agri-data/sources` | Source registry |
| `GET /agri-data/trade` | Filter by commodity, HS, country pair, flow, year and pagination |
| `GET /agri-data/prices` | Filter by commodity, country, date and pagination |
| `GET /agri-data/prices/export` | CSV of permitted price records |
| `POST /agri-data/admin/imports` | Queue reviewed price records |
| `POST /agri-data/admin/comtrade` | Queue scoped public preview |
| `POST /agri-data/admin/faostat-matrix` | Queue reviewed FAOSTAT file rows |
| `POST /agri-data/admin/agmarknet` | Queue configured OGD resource |
| `GET /agri-data/admin/imports` | Inspect organization import jobs |
| `PATCH /agri-data/admin/imports/{id}` | Pause or resume a schedule |
| `POST /agri-data/admin/imports/{id}/retry` | Retry a failed job |
| `GET /agri-data/admin/quality` | Review recent flagged prices |
| `POST /agri-data/admin/prices/{id}/review` | Record a review decision |
| `GET /agri-data/admin/prices/{id}/revisions` | Inspect correction history |
| `GET`, `POST /agri-data/alerts` | List or create private alerts |
| `PATCH`, `DELETE /agri-data/alerts/{id}` | Pause, resume or remove an alert |

## Local verification and staging

Run `backend/.venv/Scripts/python.exe scripts/run_agri_data_checks.py` from the repository root. The script requires local PostgreSQL on port 5439 and creates and drops a uniquely named test database. It migrates and seeds only that database, then runs synthetic tests. Run frontend lint, TypeScript and build using the repository's normal commands.

Staging needs the migration role, runtime grants and RLS checks, an active worker, approved source rights and optional OGD credentials. Verify real provider schemas, limits, freshness and source permissions before enabling imports. The catalog is a starting set and its classification suggestions need review. APEDA, DGFT and UAE remain reference sources. FAOSTAT file import needs a reviewed mapping; its legacy live adapter is disabled. No paid service or production resource is required for local testing.

Migration `d2e3f4a5b6c7` adds the data tables. Its downgrade drops their contents. Back up and verify recovery before a downgrade. Existing trade observations remain in place.

## Trade report redistribution

Comtrade and FAOSTAT imports default to no report redistribution. An administrator can explicitly record permission after reviewing the applicable source terms. Report exports recheck the current observation and permission, and omit changed or unapproved rows. Existing observations without recorded permission are excluded from exports. Source attribution remains in the report.
# Trade report redistribution

Comtrade and FAOSTAT imports default to no report redistribution. An administrator can explicitly record permission after reviewing the applicable source terms. Report exports recheck the current observation and permission, and omit changed or unapproved rows. Existing observations without recorded permission are excluded from exports. Source attribution remains in the report.
