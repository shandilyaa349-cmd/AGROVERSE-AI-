# Trade operations workspace

## Scope

The signed-in workspace at /trade-operations manages records for the buyer and supplier of an agreed order. Shipment data is entered by participants. It does not establish carrier location, customs clearance, legal compliance, or payment status.

## Architecture

- `trade_shipments` links multiple shipments to an order. The order supplies the commodity, unit, parties and agreed Incoterm. Creation locks the order while validating the total allocation. Cancelled allocations are released.
- `trade_shipment_events` preserves milestone history, actor, occurrence time, recording time and manual/simulated provenance. Status moves through planned, documents prepared, dispatched, in transit, arrived and delivered. Cancellation is available before dispatch. Exception events do not change the shipment status.
- `trade_operation_documents` records document type, owner, version and review state. Files use the existing private storage validation and quota controls. Uploads are private by default. Sharing explicitly grants the order counterparty access. Only the other party can review a shared upload. Review is not customs approval.
- `trade_shipment_costs` and `trade_shipment_issues` are private to the recording organization. Costs retain currency, basis and optional unit. Issues retain assignment and status history.
- Organization-scoped PostgreSQL RLS and API permissions protect access. The existing order-linked inquiry composer handles discussions. In-app notifications respect per-user trade alert preferences. The scheduler uses locked records and flags to avoid duplicate overdue and missing-document alerts.

## API

All paths below are under `/api/v1/trade-operations` and require authentication.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /overview | Authorized counts, upcoming arrivals, delivery performance and own cost totals |
| GET, POST | /shipments | Filtered, paginated register and creation |
| GET | /shipments/{id} | Detail, timeline, visible documents and own issues and costs |
| POST | /shipments/{id}/events | Record a valid manual milestone |
| POST | /shipments/{id}/simulated-events | Local test/development demo orders only; requires an external event ID |
| PUT | /shipments/{id}/checklist | Replace the reviewed checklist |
| PUT | /shipments/{id}/checklist-template | Save the recorded checklist as an organization-private origin, destination and commodity-category template |
| POST | /shipments/{id}/documents | Validated private multipart upload |
| POST | /shipments/{id}/documents/{document_id}/share | Confirm sharing with the order counterparty |
| POST | /shipments/{id}/documents/{document_id}/review | Counterparty review with reason |
| GET | /shipments/{id}/documents/{document_id}/download | Authorized private download |
| POST | /shipments/{id}/costs | Record an estimate or actual cost |
| POST, PATCH | /shipments/{id}/issues, /shipments/{id}/issues/{issue_id} | Record or resolve an internal issue |
| GET | /shipments/{id}/assistant | Deterministic recorded-data summary and timeline citations |
| GET | /report | Authorized CSV, filtered by creation dates, commodity, country and status |
| GET, PUT | /notification-preference | In-app alert preference for the current user and organization |
| GET | /integrations | Carrier connection state and last simulated event time |

## Guidance and data

Default document checklist items are conditional. An authorized participant can record applicability, a reviewed date, notes and an official source. Saved lane templates apply to new shipments created by that organization. India rice guidance links to [APEDA](https://apeda.gov.in/Requirement_Export_Rice), [DGFT](https://www.dgft.gov.in/) and [UAE MOCCAE consignment release guidance](https://moccae.gov.ae/ar/services/release-of-agricultural-products-consignment) (Arabic, accessed 2026-12-16). These are starting points for qualified review. Destination requirements and current notices must be checked independently. No customs decision is inferred.

ASK opens with a draft question and adds an authorized, deterministic summary and timeline citations after the research job. Private shipment context is not sent to external providers. Document content can be uploaded separately to the existing ASK document library subject to its permissions. Shipment uploads are not automatically indexed in ASK.

## Carrier integration

The `TrackingAdapter` protocol defines normalization into a validated `TrackingEvent`. The local simulator requires a demo order, a development/test environment and a unique provider event ID. Repeated IDs with the same status are idempotent. Live connections, inbound webhooks and polling remain disabled. A future provider requires authorization, signed event verification, replay protection, provider-specific mapping and independent staging testing.

## Operations

Apply the Alembic migration through the normal reviewed migration process. Test with a runtime role subject to RLS and a separate migration role. Back up before a staging migration. Downgrading drops the new shipment tables and their data, so use a backup or forward repair when records exist. Configure the existing durable scheduler to run the alert tick. Real email, payments, freight booking and customs filing are outside this workspace.

## Local verification

On 2026-12-16, the disposable PostgreSQL runner passed migration upgrade, downgrade and re-upgrade, the synthetic two-party shipment acceptance test, and scheduler tests. The acceptance test covers split allocations, private and shared documents, review, issues, costs, CSV, alerts, ASK citations and unrelated-organization denial. The browser smoke uses intercepted synthetic API responses at 390, 768 and 1440 pixels. Frontend lint, TypeScript, auth tests and the Next.js build were checked locally. Live carrier, cloud storage and staging behavior remain unverified.
