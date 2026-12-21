# Developer Portal and Partner API v1

## Architecture and access

Open /developers after signing in as a workspace owner or administrator. The
existing JWT and membership system protects management. Partner endpoints live
under /api/partner/v1 and accept X-API-Key only. Keys are random, shown once,
stored as SHA-256 hashes, scoped to an organization and application, and
checked against the creator's current membership on each request. Expiration,
revocation and rotation take effect on the next request. Rotation immediately
revokes the old key. Treat keys as server-side secrets.

The management API is /api/v1/developer. It provides applications, keys,
rotation, revocation, sandbox reset and aggregate usage exports. All management
operations require workspace owner or admin access. Key creation and changes
are audited without recording secrets. Private request bodies and query strings
are excluded from usage records.

## Sandbox and live access

Create an application and a sandbox key in the portal. The sandbox returns
clearly labeled synthetic India–UAE rice examples. RFQ writes and research
runs persist only synthetic records under the application. Research runs are
deterministic examples and never invoke external providers. Reset removes the
application's synthetic writes and runs, leaving keys and usage intact. Writes
require an Idempotency-Key of 8–100 characters. Reusing it with a different
payload returns 409.

Live keys are disabled by default. An operator may separately enable
DEVELOPER_LIVE_KEYS_ENABLED only after reviewing deployment, permissions and
data policy. Live keys support read-only public approved catalog records and
organization-owned RFQs and shipments. Research and writes remain sandbox-only.
Demo records are excluded from live responses. No cloud resource or live key
is created by this implementation.

## Documentation and errors

The curated schema at /api/partner/v1/openapi.json is generated from the
actual partner routes and includes their reachable request/response schemas.
The full internal FastAPI schema is for local engineering use. Authenticate
with X-API-Key. List endpoints use limit (1–100) and offset. Product search
accepts q. A 401 indicates an invalid, expired or revoked key. A 403 indicates
a missing scope or disabled operation. A 422 indicates invalid input. A 429
includes Retry-After in seconds. Errors use the platform request ID envelope.

## Scopes

| Scope | Operation | Live |
| --- | --- | --- |
| marketplace:read | GET products | Yes |
| suppliers:read | GET suppliers | Yes |
| buyers:read | GET buyers | Yes |
| rfqs:read | GET rfqs | Yes, own organization |
| rfqs:write | POST rfqs | No |
| research:read | GET research | No |
| research:run | POST research | No |
| shipments:read | GET shipments | Yes, order parties |

All keys are read/write only within their granted scopes. Live access requires
operator opt-in and a non-demo organization. No endpoint starts paid research.

## Rate limits and usage

DEVELOPER_KEY_REQUESTS_PER_MINUTE defaults to 60 and
DEVELOPER_ORG_REQUESTS_PER_MINUTE to 300. PostgreSQL atomic upserts enforce
fixed UTC minute windows across workers. Invalid keys remain protected by
the existing global request limiter. Usage counts authenticated requests,
including scope and rate-limit denials, grouped by route, key and status.
Failed authentication is excluded. Recorded elapsed time covers handler
execution. Usage recording is best effort if its database write fails.
Set a retention and cleanup policy for request and window rows before launch.
CSV exports are available only to workspace administrators.
Owners and admins can lower individual key and organization limits in the
portal. Operator settings remain hard ceilings. Synthetic research runs have
an additional organization limit of 10 per minute by default, configurable
with DEVELOPER_RESEARCH_REQUESTS_PER_MINUTE. Idempotent retries do not
consume the research-run allowance again. Each sandbox holds at most 1,000
RFQs and 1,000 research examples before a reset is required.

## Examples and integration templates

Server-side clients are in examples/developer/client.py and client.ts.
Set AGROVERSE_API_KEY in a secure server environment. Use HTTPS outside
loopback. The clients refuse redirects, bound retries, and require an
idempotency key for writes. Reuse the same key and payload when retrying.

| Integration | Suggested sandbox workflow |
| --- | --- |
| Exporter ERP | Search products, read RFQs and shipment milestones |
| Buyer procurement | Search products and suppliers, create a synthetic RFQ |
| Supplier inventory | Read product listings; inventory writes are unsupported |
| Trade intelligence | Read synthetic research examples, run a synthetic example |
| Shipment monitoring | Read manually recorded shipment milestones |

The portal explorer permits sandbox GET requests only. Keys entered there
remain in component memory and are cleared when leaving the tab.

## Webhooks

External delivery is disabled. The local signing contract in
app/services/partner_webhooks.py signs the exact body as
HMAC-SHA256(event_id.timestamp.body). Receivers must verify the timestamp
within five minutes, compare signatures in constant time and atomically
consume event IDs to prevent replay. A future delivery service needs
per-destination signing secrets, authorized event subscriptions, HTTPS
destination validation with DNS/IP pinning, private-network blocking, bounded
retries, idempotency and delivery history. No outbound sender is enabled.

## Version policy

The partner contract is versioned under /v1. Additive changes are preferred.
Breaking changes require a new major path and a published migration and
deprecation notice before removal. Changes to the curated schema should be
reviewed alongside client compatibility tests.

## Release checks

Use the disposable PostgreSQL runner for the synthetic acceptance tests.
Review actual test results in the implementation report. Live integration,
credential rotation in a deployed environment, retention policies and
external webhook delivery remain unverified and require separate approval.

Local verification on 2026-12-18 used a disposable PostgreSQL database.
The three developer tests passed, including runtime RLS isolation, key
rotation and revocation, scope and limit denials, sandbox idempotency,
Python client requests and webhook signature checks. Frontend lint,
TypeScript, authentication tests and the production build passed. Ruff
passed and the backend type gate reported no errors beyond its baseline.
The TypeScript SDK example passed a standalone type check. Browser-level
portal interaction and live-provider deployment were not verified.

