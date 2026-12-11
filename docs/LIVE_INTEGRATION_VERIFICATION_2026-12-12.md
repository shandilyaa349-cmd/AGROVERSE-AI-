# AGROVERSE AI — Live staging integration verification

**Date:** 2026-12-12 (Asia/Calcutta)  
**Requested baseline:** `8064e2b2ed6787bd8d8c2ca59c7ce104d682ad2e` (`47f7cbd` included)  
**Verification fix:** `f594ad8d532f129b745b66534c2906a9671625b8`  
**Scope:** read-only staging verification plus a low-risk CI fix. No production database, production deployment, real outreach, or real email was used.

## Executive result

The public staging surface is reachable and the repository release gates are green after one CI defect was fixed. The application is **not production-ready** because the deployed Worker is still running development security settings and the external runtime integrations are not proven in the deployed environment.

**Recommendation: NO-GO for production.**

The public frontend smoke test passed 13/13 routes with no browser console errors. Public catalog and trade read paths returned `200`, readiness returned `200`, and CORS preflight returned `200` for the frontend origin. Authenticated, write-capable and provider-backed workflows were not run because no isolated staging credentials/database branch were available and the target Worker is not demonstrably a separate production-safe environment.

## Evidence index

- Repository baseline: `git rev-parse HEAD` -> `8064e2b2ed6787bd8d8c2ca59c7ce104d682ad2e`; branch `staging`.
- CI failure at the baseline: GitHub Actions run [48858870626](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48858870626), backend lint failed with `F822 Undefined name ApprovalEvent in app/models/outreach.py:350`; remaining jobs were skipped.
- CI after the fix: GitHub Actions run [48861698141](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48861698141), all five verification jobs passed; production release gate was skipped as designed.
- Public frontend: [frontend.shandilyaa349.workers.dev](https://frontend.shandilyaa349.workers.dev/).
- Public API health: [health](https://agroverse-api.shandilyaa349.workers.dev/health), [ready](https://agroverse-api.shandilyaa349.workers.dev/ready).
- Browser evidence: `capture/live-staging-2026-12-12/` (home, products, ASK, and outreach screenshots plus a Playwright recording).
- Local-only prior evidence was not relabeled as live evidence; it remains in the existing reports referenced below.

## 1. Neon database

### Tested

- Read-only Cloudflare inspection of the deployed Hyperdrive origin and Worker bindings.
- Public API readiness and database-backed catalog reads.
- Local migration graph inspection without applying a migration to a remote database.

### Evidence

- `GET /health` -> `200`, `status=ok`, but `environment=development`.
- `GET /ready` -> `200`, `database=connected`, `admin_database=connected`.
- `GET /api/v1/categories` -> `200` with 10 categories.
- `GET /api/v1/products?limit=1` -> `200`.
- `GET /api/v1/companies?limit=1` -> `200`.
- Cloudflare reports one deployed `HYPERDRIVE` binding targeting the Neon pooler and runtime user `agroverse_runtime`; the deployed Worker has no separately observed admin Hyperdrive binding.
- Local Alembic head is `ab12cd34ef56`; this is a repository expectation, not proof of the live Neon revision.

### Passed

- The deployed Worker can reach a database through Hyperdrive sufficiently for readiness and public read queries.
- The repository migration graph has one local head.

### Failed or blocked

- **Blocked:** live Neon migration revision, schema drift, role privileges, RLS behavior with two tenant identities, pooling mode, and TLS enforcement were not verified. No Neon MCP is connected and no authorized isolated Neon branch credential was available.
- **Blocked:** no migration was applied or rolled back against Neon. The only safe next test is an isolated branch, never the production database.

## 2. Cloudflare infrastructure

### Tested

- Read-only Cloudflare Worker inventory, deployed settings, versions, bindings, schedules, and workers.dev relationships.
- Public health/readiness, CORS preflight, protected-route responses, unknown-route handling, and browser route smoke.
- Local `backend/wrangler.jsonc` and `backend/worker.py` compared with deployed configuration.

### Evidence

- API Worker `agroverse-api` is deployed and reachable at `https://agroverse-api.shandilyaa349.workers.dev`, with Hyperdrive only; no schedules were configured.
- Frontend Worker `frontend` is deployed and reachable at `https://frontend.shandilyaa349.workers.dev`, with an Assets binding.
- Deployed API health reports `environment=development`.
- `GET /api/v1/security/posture` -> `200` with `environment=development`, `turnstile_mode=local_test`, `turnstile_enforce=false`, `turnstile_fail_closed=true`.
- Cloudflare settings expose secret names only; secret values were not read. The API deployment has database, JWT, Gemini, and Groq-compatible secret names, but no observed Resend, Turnstile, R2/storage, Workers AI, or scheduler binding.
- CORS `OPTIONS` requests for `/api/v1/products`, `/api/v1/auth/login`, and `/api/v1/ask/providers/status` returned `200` with `Access-Control-Allow-Origin: https://frontend.shandilyaa349.workers.dev` and authorization/content-type allowed.
- Public browser smoke: 13/13 routes returned `200` with no console errors. Read-only catalog and trade API calls returned `200` from the frontend.
- Protected calls returned expected `401`: `/api/v1/auth/me`, `/api/v1/integrations/catalog`, `/api/v1/email/status`, `/api/v1/integrations`, and `/api/v1/notifications`. An unknown API route returned `404`.

### Passed

- Frontend-to-Worker public connectivity, CORS preflight, request IDs, public catalog rendering, and protected-route denial are live.
- The repository CI release gates are green on `f594ad8`.

### Failed or blocked

- **P1 failure:** the deployed Worker is not in production mode even though the repository Wrangler config declares `APP_ENV=production`; the live binding is missing `APP_ENV`.
- **P1 blocker:** there is no deployed cron schedule or durable background consumer for ASK/monitor work. The code defaults `MONITOR_SCHEDULER_ENABLED=false` in the Worker bridge.
- **P1 blocker:** the deployed runtime has only one Hyperdrive binding; separate runtime/admin privileges are not proven.
- **P1 blocker:** production Turnstile, Resend, durable storage, Workers AI, and scheduler bindings are absent or unverified.
- No deployment was performed because the available public Worker could not be proven to be a separate isolated staging target.

## 3. MCP servers

### Tested

- Repository configuration and feature flags were inspected.
- Local MCP client/server code and safety guards were compared with the deployed API surface.
- The protected integrations endpoint was probed without credentials.

### Evidence

- Repository defaults keep `ASK_MCP_CLIENT_ENABLED=false` and `ASK_MCP_SERVER_ENABLED=false`.
- No remote MCP endpoint, app MCP server URL, or authorized staging MCP credential is configured in the project.
- `GET /api/v1/integrations` -> `401` without a tenant token.

### Passed

- Local tests and existing audit evidence cover disabled-by-default policy, tenant grants, SSRF checks, tool confirmation, and stdio allowlisting.

### Failed or blocked

- **Blocked:** no live remote MCP endpoint was configured or called, so tool enumeration, schema validation, authenticated routing, timeout behavior, and safe test-data execution remain unverified.
- Codex-side Cloudflare/GitHub/TinyFish/Gmail/Resend connectors are not evidence that the AGROVERSE deployed runtime has an MCP connection.

## 4. Ollama and AI brain

### Tested

- Intended deployment configuration and provider status path.
- Local loopback availability check only, explicitly not treated as deployment evidence.

### Evidence

- `GET /api/v1/ask/providers/status` -> `404`; the documented ASK provider status path is outside the `/api/v1` prefix and was not authenticated in this run.
- `GET http://127.0.0.1:11434/api/tags` -> connection refused: `No connection could be made because the target machine actively refused it. (127.0.0.1:11434)`.
- The Worker has no binding that can reach developer-loopback Ollama and no Workers AI binding was observed.
- Existing local reports document prior Ollama model/tool-call tests and deterministic fallback; those are not live Worker evidence.

### Passed

- The deployed API does not expose a false provider result through the tested protected path; no fabricated AI response was accepted.

### Failed or blocked

- **Blocked:** no reachable authenticated Ollama endpoint exists for the deployed runtime.
- **Unverified:** Gemini/Groq live inference, structured output, tool calling, fallback logging, latency, and factuality were not executed.
- **Unverified:** Workers AI inference was not executed because no binding was deployed.

## 5. TinyFish research pipeline

### Tested

- Read-only TinyFish account connectivity, wallet state, run history, and profile state.
- Project flags, adapter configuration, and deployed Worker bindings.

### Evidence

- TinyFish read-only connector returned a wallet and `0` recent runs; no research or browser run was created.
- The only available browser profile has no recorded signed-in sites.
- Project defaults keep TinyFish disabled; the deployed Worker settings did not expose TinyFish activation bindings.

### Passed

- No metered research run, browser session, contact discovery, or external write was started.
- Existing local adapter tests cover lifecycle mapping and failure handling only.

### Failed or blocked

- **Blocked:** the required chain from ASK through TinyFish, source verification, database persistence, and frontend report was not executed in staging because the app integration is disabled and no isolated authenticated staging account was available.
- No company, contact, source, verification result, or AI answer was fabricated.

## 6. Sellbird outreach

### Tested

- Repository Sellbird-inspired workspace and outreach boundaries.
- Protected integrations route without credentials.
- Existing local approval/suppression/tenant tests were used as prior evidence, not repeated as live evidence.

### Evidence

- `docs/SELLBIRD_INTEGRATION.md` describes an original, AGPL-aware integration boundary rather than copied upstream source.
- No live Sellbird MCP server or upstream workspace binding is configured in the project.
- `/api/v1/integrations` -> `401` without authentication.

### Passed

- The local implementation remains draft-first with explicit approval and suppression gates.
- No campaign was activated, autopilot was enabled, or message was sent.

### Failed or blocked

- **Blocked:** live Sellbird tool enumeration, isolated prospect import, campaign draft creation, reply classification, suppression enforcement, and tenant isolation were not verifiable without a configured staging connector and test tenant.
- The overlapping `/outreach` and `/outreach-crm` API surfaces remain a design/release risk documented in the existing audit.

## 7. Gmail and communications

### Tested

- Read-only Gmail connector profile, labels, and drafts.
- Read-only Resend domains, usage, and webhooks.
- Deployed API email status route without authentication.
- Repository integration search for a Gmail application adapter.

### Evidence

- Gmail read-only profile lookup succeeded; label listing succeeded; draft listing returned zero drafts. No Gmail mutation or send tool was called.
- Resend read-only account lookup reported `0` domains and `0` webhooks; usage was `0/100` daily and `0/3000` monthly.
- The deployed Worker has no observed `RESEND_API_KEY` binding, verified sender domain, or webhook binding.
- `GET /api/v1/email/status` -> `401` without a tenant token.
- Repository search found the Resend adapter but no Gmail adapter implementation.

### Passed

- No real email, draft send, or outreach was performed.
- The application’s local approval gate and local inbox behavior remain covered by prior tests.

### Failed or blocked

- **P1 blocker:** production Resend is not ready: no verified domain or webhook was found, and no deployed Resend secret binding was observed.
- **Blocked:** live email verification, notification delivery, Gmail draft integration, reply ingestion, attachment generation, and approval-gated outbound proof were not executed.

## 8. RAG and agent memory

### Tested

- Repository RAG implementation and migration expectations.
- Public staging access only; no authenticated upload or document write.

### Evidence

- Existing local report documents tenant-scoped lexical extraction/chunking and source/page metadata tests.
- Existing report explicitly records no verified pgvector/embedding index.
- Public protected routes require authentication; no isolated staging tenant credential was available for document ingestion, retrieval, or memory tests.

### Passed

- Local lexical RAG and citation safeguards are documented as implemented locally.
- No uploaded document or production/staging database row was created during this verification.

### Failed or blocked

- **Blocked:** live extraction, embedding retrieval accuracy, persistence across restart, citation-to-page mapping, short/long-term memory, inter-agent messaging, tenant isolation, and prompt-injection resistance were not verified in staging.
- **P2 gap:** semantic embeddings/vector persistence remain unimplemented or unverified; do not claim semantic RAG in production.

## 9. Full staging end-to-end

### Tested

- Public browser navigation across home, categories, products, suppliers, buyers, RFQs, trade intelligence, ASK, outreach, login, register, privacy, and offline routes.
- Public API health, readiness, catalog, company, trade observation, CORS, protected-route denial, and unknown-route behavior.

### Evidence

- Browser smoke: 13/13 routes `200`, correct AGROVERSE titles/content, no console errors.
- Public frontend screenshots and recording are under `capture/live-staging-2026-12-12/`.
- Read-only API results: health `200`, ready `200`, categories `200`, products `200`, companies `200`, trade observations `200`; protected endpoints returned `401`; unknown route returned `404`.

### Passed

- Public landing/catalog/navigation and frontend-to-API read connectivity.
- CORS preflight and anonymous authorization boundaries.

### Failed or blocked

- **Blocked:** registration, login, dashboard, ASK jobs/SSE, Buyer Finder authenticated actions, Supplier Finder authenticated actions, RFQ/quote/order writes, verification upload, compliance actions, live research, and outreach approval workflows were not run. Performing those writes against the only visible public Worker would violate the isolated-staging and no-real-outreach constraints.
- Live browser E2E in CI is green against its isolated CI database, but that is not the same as this external Worker’s database.

## Fixes applied

1. Corrected `backend/app/models/outreach.py::__all__`: removed the undefined `ApprovalEvent` export and exported the two models actually defined in that module, `OutreachApproval` and `OutreachAuditEvent`.
2. Added a regression test ensuring every outreach module export resolves to a defined model.
3. Verified local Ruff (`backend/app`, `backend/tests`) and the focused model suite: **4 passed**.
4. Pushed the fix to `destination/staging` as `f594ad8`.
5. Remote CI run `48861698141` is green across secret scan, Docker Compose validation, frontend checks, backend lint/migrations/pytest, and Playwright. The production approval gate was skipped.

## Remaining production blockers, in priority order

| Priority | Blocker | Required action | Status |
|---|---|---|---|
| P0 | Deployed API is running development security settings | Deploy an explicitly isolated staging Worker from the reviewed branch with `APP_ENV=production`; verify health reports production and security posture reports live Turnstile/fail-closed | Open |
| P0 | Neon live schema and privileges are unknown | Connect an authorized Neon staging branch; read migration head, schema drift, runtime/admin roles, RLS, pooling and TLS; apply/rollback only on that branch | Open |
| P0 | No durable background scheduler is deployed | Provide and verify a Worker-compatible cron/queue/workflow or separately operated worker for ASK and monitor jobs; prove recovery and logs | Open |
| P1 | Production email/storage/bot configuration is absent or unverified | Configure verified Resend domain/webhook, server-side secrets, private durable storage, Turnstile keys, and dedicated vault/JWT keys; verify fail-closed status | Open |
| P1 | External AI providers are not live-proven | Configure authorized staging Gemini/Groq/Workers AI or reachable Ollama; run explicit contract tests and record real provider responses without fallback substitution | Open |
| P1 | MCP/TinyFish/Sellbird/Gmail app integrations are not connected | Configure reviewed staging connectors and tenant grants; run safe read-only/draft-only tests; keep outbound send and autopilot disabled | Open |
| P1 | Authenticated staging E2E evidence is missing | Provide an isolated staging database branch and test tenant credentials; run registration/login, ASK, RFQ, verification, compliance, and tenant-isolation flows | Open |
| P2 | Semantic RAG and long-term memory are not verified | Decide whether lexical RAG is sufficient; if embeddings are required, provision and test the vector index and citation persistence on the staging branch | Open |
| P2 | OCI agent execution is not configured | Provide an authorized OCI staging runtime/configuration and verify scheduled/background agent execution without production data | Open |

## Go/no-go

**NO-GO for production.** The code release gate is green after `f594ad8`, and the public read-only frontend/API surface is healthy. Production promotion must wait for the open P0/P1 blockers above—especially production-mode Worker configuration, isolated Neon schema/privilege verification, durable job execution, and real provider/communications contract evidence. No production database or deployment was changed during this pass.
