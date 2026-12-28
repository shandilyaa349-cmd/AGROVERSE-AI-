# Release Gates

## 2026-12-28 Phase 1 container hardening (local branch `fix/container-hardening-phase1`)

Local Phase 1 hardening edits completed and verified (no cloud deployment or production mutation performed):
- Added platform-agnostic `docker-compose.production.yml` (`migrate`, `backend`, `ask-worker`) and `.env.production.example` for Neon pooled PostgreSQL + Upstash Redis TLS + Groq + Resend + Turnstile.
- Updated `backend/Dockerfile` to respect `$PORT` and avoid racing migrations inside scaled web containers.
- Added fail-open Redis cache wrapper (`backend/app/services/cache.py`), upgraded `public_catalog_cache.py` to support Redis generation invalidation, exposed `cache` status in `/diagnostics`, and added `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` on anonymous `/products` and `/companies` responses.
- Replaced hardcoded `_SCALAR_BINDINGS` in `backend/worker.py` with dynamic `Settings.model_fields.keys()` forwarding so declared API keys are never silently dropped.
- Moved web refresh tokens out of `localStorage` into `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth` cookies with `Origin` CSRF checks and CORS-safe unhandled `500` JSON responses.
- Expanded `scripts/check_secret_hygiene.py` to scan untracked non-ignored files and added Groq/OpenRouter/NVIDIA/Redis/PostgreSQL leak patterns.
- **External cutover still required:** provision live Neon pooled/admin URLs, Upstash `rediss://` URL, Turnstile keys, Groq/Resend secrets, deploy Docker containers, verify live `/health` reports `production` with `/docs` disabled, and retire the legacy `development`-mode `agroverse-api.shandilyaa349.workers.dev` Worker.

## AI quality gate

See [ASK quality and recovery](ASK_QUALITY.md) for deterministic baseline checks,
human review requirements and the security tests that block release.

## 2026-12-16 final integration audit

Staging and production remain **NO-GO**. See the [final integration audit](FINAL_INTEGRATION_AUDIT_2026-12-16.md) for current local evidence and outstanding checks.

## 2026-12-16 production launch preparation

**Production NO-GO.** The [launch plan](PRODUCTION_LAUNCH_PLAN.md) records public website, SEO, support, business, privacy and rollback preparation. Production requires approved policies and support ownership, verified staging acceptance, operational recovery evidence and explicit release authorization. Local checks do not establish live readiness.

## 2026-12-16 staging preparation

**NO-GO** for staging deployment. Follow the [staging runbook](STAGING_DEPLOYMENT_RUNBOOK.md) for isolated infrastructure, approval, migration, rollback and acceptance requirements. Local dry runs do not verify live resources. Production deployment remains disabled.

## 2026-12-15 audit

**Staging NO-GO. Production NO-GO.** See the [current release-readiness audit](RELEASE_READINESS_AUDIT_2026-12-15.md) for local evidence, remaining verification and infrastructure blockers. The dated material below records earlier passes and does not establish current live readiness.

Updated: 2026-12-12. Production recommendation: **NO-GO**. Staging deployment recommendation: **NO-GO pending isolated infrastructure and explicit deployment approval**.

## Required gates

- [x] GitHub CI on sprint commit `cff1587f2f87b16af61f99353df06102a218dc93`: run 50 (`48967689867`) succeeded, including PostgreSQL backend lint/typecheck/migrations/pytest, frontend lint/typecheck/build, secret scan, Docker Compose validation, and Playwright E2E.
- [x] Resend webhook security regressions: focused test set passed (19 tests); independent review found no remaining issue.
- [x] Frontend Vinext staging build: local build completed and emitted 23 routes.
- [x] Sellbird MCP safe defaults: operation/action controls use a local reviewed allowlist (empty until a real provider contract is reviewed); unknown operation values and active-state toggles fail closed. Tenant grants, admin confirmation/audit, DNS pinning and schema-drift revocation remain enforced. Local full backend suite passes; live workspace remains unverified.
- [x] Local full backend suite: 235 passed, 4 skipped, 21 warnings using local native PostgreSQL on `127.0.0.1:5439`. Docker Desktop itself remains unavailable because WSL/service startup is blocked.
- [x] ASK document runtime grants migration `f4b5c6d7e8f9`: local PostgreSQL downgrade to `f3a4b5c6d7e8` and upgrade back to head both passed. Neon staging migration remains unverified.
- [ ] Neon isolated branch current expiry, TLS, role separation, grants, migration upgrade/rollback, and two-tenant read/write isolation evidence.
- [ ] Cloudflare staging Worker, distinct runtime/admin Hyperdrive, R2 bucket and secrets configured. Native R2 binding support is implemented and contract-tested. Latest clean dry run: 36,105.10 KiB upload / 9,070.55 KiB gzip (below 64 MiB); Hyperdrive IDs remain placeholders and R2 is disabled in the account.
- [ ] Staging Cron recovery/retry/idempotency verified against the isolated database.
- [ ] Staging Groq real inference and explicit provider-failure path verified.
- [ ] TinyFish ASK research chain for India → UAE basmati, with genuine source evidence, after explicit approval to spend remaining credits.
- [ ] Gmail and Sellbird draft/approval integrations validated using authorized test data; no outbound delivery.
- [ ] Apply and roll back `f3a4b5c6d7e8` on the isolated Neon staging branch before using persisted MCP output schemas.
- [x] Local semantic RAG and persistent tenant-scoped memory: real Ollama 768-D embeddings persisted in local pgvector; new-session persistence and two-tenant retrieval/write isolation checks passed. Neon staging/RLS verification remains open.
- [ ] Authenticated two-tenant staging acceptance workflows and screenshots/evidence captured.
- [ ] Backup and recovery tested; deployment rollback documented and validated.
- [ ] Staging deployment approved by user. Production deployment is outside this task and not authorized.

## Current hard blockers

1. No isolated Neon state evidence or staging branch credential path.
2. Cloudflare `agroverse-api-staging` Worker is absent; Hyperdrive IDs are placeholders.
3. Cloudflare R2 is disabled for the account; `agroverse-private-staging` unavailable.
4. `frontend-staging` Pages configuration points at `.next`, while repository target is Vinext Worker.
5. No deployed ASK queue/Cron path for end-to-end staging verification.
6. Docker Desktop/WSL is still unavailable, although the native local PostgreSQL service allowed the full backend suite to pass.

## Latest sprint evidence (2026-12-12, base `5770849`)

- Focused storage, Worker binding, production configuration, and MCP route checks: 51 passed.
- ASK API/document plus storage/security/config/MCP focused regression set: 61 passed.
- Full backend suite: 235 passed, 4 skipped.
- Isolated MCP stdio test replay: 1 passed in 11.22s after an earlier suite contention timeout.
- Ruff check passed on the changed Python modules/tests.
- Local migration `f4b5c6d7e8f9`: downgrade and re-upgrade passed; final local head is `f4b5c6d7e8f9`.
- Cloudflare staging dry run: 1,977 modules, 36,105.10 KiB uncompressed upload, 9,070.55 KiB gzip; no deployment.
- Ollama real local inference: `llama3.2:1b` tool-call response passed; `qwen3:4b` tool-call response timed out at 30s on CPU. JSON inference and `nomic-embed-text` 768-D embedding passed.
- No Neon branch, production database, Worker deployment, DNS, email delivery, live Sellbird, or TinyFish spend was touched.

## Follow-up from 58a1bad (CI 51 passed)

- LOCAL PASSED / MOCK PASSED on 2bd19b3. Worker initialization validates settings before engines. Cron continues ASK with monitors disabled. Separate Hyperdrive identities are required. MCP lifecycle and grant policies restrict remote execution to the reviewed prospect_search query contract. 64 focused tests passed after independent review. Earlier full run before review adjustments had 242 passes and four skips.
- MOCK PASSED on 8bc8b2d. Playwright trade-recovery.spec.ts covers retry after HTTP 503 and mobile India to UAE rice guidance. Both passed. Frontend typecheck and touched-file ESLint passed. Source links cover APEDA RCAC and Dubai Municipality procedures only.
- BLOCKED for live acceptance. Verify the actual Sellbird contract before granting anything. Keep deployment, delivery and paid research on hold. Verify staging frontend origin against the final Worker hostname before rollout. Both release decisions remain NO-GO.

- LOCAL PASSED for the staging packaging script after including ReportLab, charset-normalizer and Pyodide Pillow. Two previews returned 44203.43 KiB raw and 11994.78 KiB gzip. Verified staged package directories and CPython 3.14 WASM imaging module. Live PDF rendering, CPU and memory remain BLOCKED until staging is available. Earlier package sizes excluded PDF dependencies.

- LOCAL PASSED on a49b11c. Two fresh FastAPI processes with local Ollama nomic-embed-text and PostgreSQL. After restart tenant A returned one memory, one 768-dimensional chunk and one hybrid hit with a filename citation. Tenant B returned zero for all three. MOCK PASSED for three upload cases covering vector ordering, disabled embeddings and provider failure (503 with no document). Full generated answer and deployed persistence remain NOT TESTED.
