# Engineering Task Board

Updated: 2026-12-12. Branch: `staging`. Starting HEAD reviewed: `93bc9527da72b8736e16fca8e36e6794047accd6`.

## Verified implementation in this pass

| Work item | Status | Evidence |
|---|---|---|
| GitHub CI | LIVE PASSED | Code commit `ea737647526f45913ad6623ec22981a123445686`, CI run `48948006044` concluded success with PostgreSQL-backed backend tests, frontend checks, secret scan, Docker validation, and Playwright E2E. |
| Resend webhook signature verification | LOCAL PASSED | Svix v1 signature over raw body; five-minute timestamp window; malformed signing secrets rejected. Focused backend tests: 19 passed. Independent security review found no remaining body-size issue. |
| Resend webhook body bounds | LOCAL PASSED | `Content-Length` precheck and incremental stream cap at `MAX_UPLOAD_BYTES`; oversized body rejected before JSON parsing or database writes. |
| Ollama local inference | LOCAL PASSED | Live localhost requests to qwen3:4b (JSON response and tool-call-shaped output) and nomic-embed-text (768-dimension embedding). No tool was executed. Staging inference remains unverified. |
| Next/Vinext staging build | LOCAL PASSED | `npm run build:vinext:staging` completed with `NEXT_PUBLIC_API_URL` set to the staging API URL; 23 routes emitted. No deployment performed. |
| Semantic ASK retrieval and agent memory | LOCAL PASSED (implementation/contract) | Embedding provider, pgvector column/migration, hybrid ranking in ASK, tenant-scoped `AgentMemory`, and memory context injection are implemented. Focused extraction/embedding/RAG/memory tests: 10 passed. Live PostgreSQL/pgvector migration, cross-tenant RLS, and restart persistence remain unverified. |
| Gmail outreach drafts | LOCAL PASSED (contract), LIVE UNVERIFIED | Tenant-scoped Vault OAuth refresh, Gmail draft creation, and review-confirmation gate exist; the adapter exposes no send method. Focused Gmail/outreach tests: 23 passed. Live OAuth/mailbox and reply-sync workflow remain unverified. |
| Sellbird MCP | LOCAL PASSED (API/UI contract), LIVE BLOCKED | Tenant-scoped discovery/grant/invoke routes pin DNS, fully validate JSON schemas, persist contracts/usage and encrypted per-instance credentials, revoke grants on endpoint/schema drift, require a non-empty catalog network allowlist, and audit per-call administrator approval. Tools default to blocked; server rejects discovered outbound/campaign action controls and matching invocation argument keys, operation values, and active-state toggles independent of capability labels. UI displays schemas and exact arguments. Forty-two adapter/route tests pass. No live Sellbird endpoint/workspace has been authorized and no tool was executed. |
| Cloudflare staging resources | BLOCKED | `agroverse-api-staging` Worker absent (Cloudflare API 404); `agroverse-private-staging` R2 unavailable because account R2 is not enabled (403 code 10042); `frontend-staging` Pages project exists but `.next` output is incompatible with the repository's Vinext Worker output. |
| Neon isolated staging branch | UNVERIFIED | No current connected Neon session/evidence in this pass. Do not infer branch expiry, roles, TLS, or migration state from older reports. |
| Full PostgreSQL backend suite | BLOCKED | 167 passed, 21 failed, 4 skipped; failures could not connect to local PostgreSQL at `127.0.0.1:5439`. Docker Desktop engine unavailable. Focused non-DB tests pass. |

## Next implementation sequence

1. Resolve the isolated Neon branch and separate runtime/admin credentials; then create two Hyperdrive bindings without changing production.
2. Enable R2 for the account and create `agroverse-private-staging`; bind it as private storage.
3. Create the staging API Worker and configure required secrets by name; do not deploy until separately approved.
4. Build and deploy `frontend-staging` using the Vinext Worker target, after staging deployment approval.
5. Run two-tenant India-to-UAE basmati acceptance workflow through ASK, PostgreSQL queue/Cron, source evidence, and downloadable report. Preserve TinyFish credit until this pipeline is live and the user authorizes usage.
6. Apply and verify the MCP schema migration only on the isolated Neon staging branch; then validate schema discovery and safe draft tools using an authorized staging Sellbird workspace. Keep campaigns inactive and do not send. Verify Gmail OAuth/drafts with an isolated mailbox and implement/verify reply sync if required. Verify semantic RAG and memory against isolated PostgreSQL for migration, RLS, cross-tenant retrieval, and restart persistence before marking dependent features ready.

## Release boundary

No production database was accessed or changed. No Worker or Pages deployment, DNS change, email delivery, campaign activation, autopilot activation, or paid TinyFish request was performed.

The staging backend dry run completed with `-Environment staging -DryRun`. Wrangler reported 1,977 modules, 36,064.93 KiB total modules, 36,069.11 KiB total upload (9,064.63 KiB gzip), then exited without deployment. The package's uncompressed upload is approximately 35.22 MiB, below Cloudflare's documented 64 MiB uncompressed Worker size limit. This does not validate placeholder Hyperdrive IDs, R2 enablement, startup CPU, live bindings, or deployed runtime behavior.
