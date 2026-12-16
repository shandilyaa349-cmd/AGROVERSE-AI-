# Engineering Task Board

## 2026-12-16 integration follow-up

Review the [final integration audit](FINAL_INTEGRATION_AUDIT_2026-12-16.md). Staging acceptance, live integrations and production authorization remain open.

## 2026-12-15 release audit

See the [current audit](RELEASE_READINESS_AUDIT_2026-12-15.md) for verification results and open gates. Keep staging and production release gates open until the isolated infrastructure and live acceptance checks are verified.

Updated: 2026-12-12. Branch: `staging`. Sprint base and reviewed HEAD: `5770849b15e5388a097a3f99836c7bd51602707e`.

## Verified implementation in this pass

| Work item | Status | Evidence |
|---|---|---|
| GitHub CI | LIVE PASSED | Code commit `ea737647526f45913ad6623ec22981a123445686`, CI run `48948006044` concluded success with PostgreSQL-backed backend tests, frontend checks, secret scan, Docker validation, and Playwright E2E. |
| Resend webhook signature verification | LOCAL PASSED | Svix v1 signature over raw body; five-minute timestamp window; malformed signing secrets rejected. Focused backend tests: 19 passed. Independent security review found no remaining body-size issue. |
| Resend webhook body bounds | LOCAL PASSED | `Content-Length` precheck and incremental stream cap at `MAX_UPLOAD_BYTES`; oversized body rejected before JSON parsing or database writes. |
| Ollama local inference | LOCAL PASSED | Live localhost requests to qwen3:4b (JSON response and tool-call-shaped output) and nomic-embed-text (768-dimension embedding). No tool was executed. Staging inference remains unverified. |
| Next/Vinext staging build | LOCAL PASSED | `npm run build:vinext:staging` completed with `NEXT_PUBLIC_API_URL` set to the staging API URL; 23 routes emitted. No deployment performed. |
| Semantic ASK retrieval and agent memory | LOCAL PASSED | On the isolated local PostgreSQL/pgvector instance, extracted a synthetic text document, generated a real 768-dimensional Ollama embedding, stored/retrieved it with citation `Lines 1-1`, then opened a new DB session and confirmed persistence. Two synthetic tenants: retrieval returned only tenant A's 1/2 chunks and 1/2 memories; tenant A update of tenant B rows affected 0 rows; tenant B memory insert was rejected. This is local evidence, not Neon staging evidence. |
| Gmail outreach drafts | LOCAL PASSED (contract), LIVE UNVERIFIED | Tenant-scoped Vault OAuth refresh, Gmail draft creation, and review-confirmation gate exist; the adapter exposes no send method. Focused Gmail/outreach tests: 23 passed. Live OAuth/mailbox and reply-sync workflow remain unverified. |
| Sellbird MCP | LOCAL PASSED (safe contract), LIVE BLOCKED | Tenant-scoped DNS-pinned discovery/grant/invoke and schema-drift revocation remain enabled. New exact operation/control allowlist defaults to empty; unknown operation fields and active toggles are denied, while tools remain tenant-granted and administrator-confirmed. Focused integration route/security tests pass within the 235-test backend suite. No live Sellbird workspace/tool was authorized or executed. |
| Cloudflare staging resources | BLOCKED | `agroverse-api-staging` and distinct staging Hyperdrives still require account setup. R2 native binding integration is now implemented and tested, but Cloudflare R2 remains disabled (403 code 10042). Staging Next/Vinext target remains un-deployed pending the deployment checkpoint. |
| Neon isolated staging branch | UNVERIFIED | No current connected Neon session/evidence in this pass. Do not infer branch expiry, roles, TLS, or migration state from older reports. |
| Local backend suite | LOCAL PASSED | Native local PostgreSQL on `127.0.0.1:5439` was available; full suite: 235 passed, 4 skipped, 21 warnings. One earlier isolated stdio MCP timeout passed on isolated replay (1 passed, 11.22s). Docker Desktop itself remains blocked by unresponsive WSL/service access. |
| Cloudflare R2 storage | LOCAL PASSED (binding contract), LIVE BLOCKED | Native `PRIVATE_STORAGE` bucket adapter is wired to async ASK and verification upload/download paths, with S3/MinIO configuration kept separate. R2 fake-binding CRUD and fail-closed binding tests pass. Live bucket cannot be provisioned while account R2 is disabled. |
| Migration `f4b5c6d7e8f9` | LOCAL PASSED | Local PostgreSQL Alembic downgrade from `f4b5c6d7e8f9` to `f3a4b5c6d7e8`, then upgrade back to sole head `f4b5c6d7e8f9`, both succeeded. Neon branch was not accessed. |

## Next implementation sequence

1. Resolve the isolated Neon branch and separate runtime/admin credentials; then create two Hyperdrive bindings without changing production.
2. Enable R2 for the account and create `agroverse-private-staging`; bind it as private storage.
3. Create the staging API Worker and configure required secrets by name; do not deploy until separately approved.
4. Build and deploy `frontend-staging` using the Vinext Worker target, after staging deployment approval.
5. Run two-tenant India-to-UAE basmati acceptance workflow through ASK, PostgreSQL queue/Cron, source evidence, and downloadable report. Preserve TinyFish credit until this pipeline is live and the user authorizes usage.
6. Apply and verify the MCP schema migration only on the isolated Neon staging branch; then validate schema discovery and safe draft tools using an authorized staging Sellbird workspace. Keep campaigns inactive and do not send. Verify Gmail OAuth/drafts with an isolated mailbox and implement/verify reply sync if required. Verify semantic RAG and memory against isolated PostgreSQL for migration, RLS, cross-tenant retrieval, and restart persistence before marking dependent features ready.

## Release boundary

No production database was accessed or changed. No Worker or Pages deployment, DNS change, email delivery, campaign activation, autopilot activation, or paid TinyFish request was performed.

The staging backend dry run completed with `-Environment staging -DryRun` after the R2 adapter change. Wrangler reported 1,977 modules and 36,105.10 KiB total upload (9,070.55 KiB gzip), then exited without deployment. The uncompressed upload is approximately 35.26 MiB, below Cloudflare's documented 64 MiB Worker limit. Hyperdrive IDs are placeholders; no real deployment or binding validation occurred.

Focused R2/Worker/config/MCP tests: 51 passed. ASK API, document, storage, Worker binding, production configuration, and integration MCP regression tests: 61 passed. Ruff check passed for changed Python files. Commit `cff1587f2f87b16af61f99353df06102a218dc93` was pushed to `staging`; GitHub Actions run 50 (`48967689867`) concluded success, including backend lint/typecheck/migrations/pytest, frontend lint/typecheck/build, secret scan, Docker Compose validation, and Playwright E2E.

## Follow-up from 58a1bad (CI 51 passed)

- LOCAL PASSED / MOCK PASSED on 2bd19b3. Worker initialization validates settings before engines. Cron continues ASK with monitors disabled. Separate Hyperdrive identities are required. MCP lifecycle and grant policies restrict remote execution to the reviewed prospect_search query contract. 64 focused tests passed after independent review. Earlier full run before review adjustments had 242 passes and four skips.
- MOCK PASSED on 8bc8b2d. Playwright trade-recovery.spec.ts covers retry after HTTP 503 and mobile India to UAE rice guidance. Both passed. Frontend typecheck and touched-file ESLint passed. Source links cover APEDA RCAC and Dubai Municipality procedures only.
- BLOCKED for live acceptance. Verify the actual Sellbird contract before granting anything. Keep deployment, delivery and paid research on hold. Verify staging frontend origin against the final Worker hostname before rollout. Both release decisions remain NO-GO.

- CI 52 passed at 2b60fe1. Local Vinext build included the staging API and no default port-8001 loopback URL. Worker dry run at this revision was 36109.18 KiB raw and 9071.88 KiB gzip. Account quota and deployed CPU are unverified.
- LOCAL PASSED for Ollama advisory tool validation. The 1B model returned schema fields instead of a query and the client rejected them on replay. The 3B model returned one ask_search proposal containing basmati. No tool execution or live buyer verification is implied. Four negative cases failed before validation, then all 23 ASK engine tests passed including charging invalid proposals.

- a49b11c fixes NULL embeddings on ASK uploads. Direct assignment avoids querying pending inserts. Verify full answer citations on staging after deployment approval.
