# Business Intelligence workspace

Open `/business-intelligence` while signed in. The workspace uses FastAPI and PostgreSQL aggregates over the caller's authorized trade records. It does not create a public analytics feed. The dashboard, exports and ASK handoff use the same validated filters. All dates are inclusive UTC calendar days, up to 367 days. An order's reporting period is based on its creation date, and its current status is used. RFQs and quotations use their own creation dates. Synthetic records are excluded unless explicitly included.

## Metrics and limitations

* Active buyers and suppliers are distinct organizations on period RFQs and quotations respectively. An active RFQ is currently open, quoted or negotiating.
* Quotation counts use distinct RFQ/supplier pairs. Response time is the mean time from RFQ creation to the first quotation in the selected period for each pair, excluding negative intervals. The observation count is shown.
* Conversion is period RFQs with a linked non-canceled order divided by period RFQs. Linked orders may have been created outside the reporting period. No RFQs means the percentage is unavailable.
* Order counts and quantities exclude canceled orders. Quantities are grouped by commodity and original unit. Recorded order values are grouped by commodity and original currency and represent commitments, not collected revenue.
* Delivery performance is delivered shipments arriving on or before their recorded estimate divided by delivered shipments with both dates. Supplier profiles show observation counts, accepted RFQ/supplier pairs, delivered orders, verified document checklist entries and recorded quantity issues. Verification status is the company record's current status and is not a performance rating.
* Document completeness uses recorded document checklist entries only. Unrecorded requirements are not counted. Research counts are jobs created in the period grouped by current status.
* Financial views require billing permission. Logistics amounts retain their recorded currency and basis. Paid invoice amounts are in minor units and simulated invoices are labeled separately. AI costs are recorded estimates in USD. No currency conversion is performed.
* External trade observations are separate from workspace activity. They are shown only for a selected commodity and country, with source and retrieval date. Reports and downloads include only records explicitly marked for redistribution. Coverage depends on the available source records and their licensing.
* Alerts are rules for review, not supplier ratings. They include overdue estimated arrivals, pending document reviews, unresolved quantity issues and failed research. Comparable quotes require the same RFQ, currency and unit, at least two suppliers and a maximum price at least twice the minimum. Response-time alerts compare the two halves of the reporting window, requiring at least three observations in each and a 25% increase. Each rule returns at most 30 matching records. Acknowledgements are personal.

## Access and architecture

Every BI endpoint requires RFQ, quotation and order read permissions. Document and research aggregates require their corresponding read permissions. Billing data additionally requires `billing.read`. Private views and schedules belong to the creating user and organization. Organization-visible layouts require workspace management permission to create or modify. Layouts contain filters and widget choices, not metric snapshots. PostgreSQL RLS protects BI artifacts by organization, with explicit ownership checks for private artifacts.

The API is under `/api/v1/business-intelligence`.

| Method and path | Purpose |
| --- | --- |
| `GET /` | Aggregates, definitions, alerts and source observations |
| `GET /parties`, `GET /suppliers` | Scoped filter choices and paginated supplier profiles |
| `GET /records/{rfqs,quotations,orders}` | Paginated supporting records |
| `GET /views`, `POST /views`, `PUT /views/{id}`, `DELETE /views/{id}` | Saved layouts |
| `POST /alerts/ack` | Acknowledge a currently matching alert idempotently |
| `GET /export?format=csv\|pdf` | Authorized snapshot export with private, no-store responses |
| `POST /reports` | Create a private Research Report Builder draft without financial data |
| `GET /schedules`, `POST /schedules`, `PATCH /schedules/{id}`, `DELETE /schedules/{id}` | Personal local-summary schedules |
| `POST /runs/{id}/{cancel,retry}` | Request cancellation or retry of a failed/canceled run |

Filters include `start`, `end`, `commodity`, `supplier`, `buyer`, `origin`, `destination`, `order_status`, `rfq_status`, and `include_demo`. Supplier and buyer identifiers are organization UUIDs. Country filters match recorded values case-insensitively. Pagination uses `offset` and `limit`.

ASK receives a filter handoff and recomputes a bounded, permission-checked metric snapshot on the server. The snapshot excludes billing and document content. ASK's existing provider privacy, budget and consent controls apply. Answers can cite the workspace snapshot and should describe limitations without inferring causation. No provider request is made by local scheduled summaries.

The existing scheduler enqueues `bi_summary` jobs using row locks and unique occurrence keys. The existing worker leases and retries jobs, rechecks current membership and permissions, and records results locally. Weekly and 30-day schedules begin after the first interval and use a rolling window ending today. Pausing or deleting a schedule prevents subsequent execution. The visible dashboard refreshes schedule status every minute. External delivery is disabled. Start the ASK worker alongside the API for scheduled work.

## Local use and verification

From PowerShell, with the project's local PostgreSQL and Python/Node dependencies installed:

```powershell
Set-Location 'D:\AGO AI\Aggro-AI'
.\scripts\start_local.ps1
```

Open [Business Intelligence](http://127.0.0.1:3001/business-intelligence). Sign in with an authorized local account. The startup script checks the loopback PostgreSQL configuration and applies local migrations. For an isolated test database on the local 5439 cluster, run:

```powershell
Set-Location 'D:\AGO AI\Aggro-AI\backend'
.\.venv\Scripts\python.exe -m scripts.test_business_intelligence_local
```

The test runner creates and removes a uniquely named disposable database. It refuses non-local database configuration. Browser checks use synthetic API responses and an existing Next build. `node scripts/check_bi_browser.mjs` expects a build at `.next-bi-check`, configured with `ASK_QA_BUILD_DIR=.next-bi-check` during build, and Playwright with Edge installed.

Local verification passed the migration and four BI tests, including organization isolation, permissions, exports, source redistribution, expired-lease recovery and ASK handoff. Ten warm synthetic dashboard runs with 500 RFQs and 500 orders measured p50 334.5 ms and nearest-rank p95 454.6 ms in the final run. An earlier run during the build measured 576.4 ms and 871.2 ms respectively, illustrating possible resource contention. These are service-level timings. Production load and network latency were not measured. Synthetic browser checks passed at 375, 390, 768 and 1440 px, including dark-theme overflow checks. Frontend lint, TypeScript, auth tests and production build passed. Live providers, staging performance and production traffic were not tested.

## Remaining limitations

The dashboard requires all three trade read permissions. Scheduled insights are local snapshots and do not send notifications. Reports do not include financial data by design. External statistics and document completeness can be sparse. The initial aggregate queries and anomaly limits should be profiled against representative staging data before a larger rollout. Real provider inference requires the existing consent and budget configuration.
