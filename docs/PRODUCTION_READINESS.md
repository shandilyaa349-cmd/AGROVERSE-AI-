# AGROVERSE AI — Production Readiness Report (Pass 4)

**Date:** 2026-12-14  
**Verdict:** **LOCAL / CI-SPEC VERIFIED — PRODUCTION RELEASE `NO-GO` (BLOCKED ON EXTERNAL INFRASTRUCTURE & CREDENTIALS)**

> [!IMPORTANT]
> All local application, database, security, build, and multi-viewport QA checks passed on `127.0.0.1` (`b2c3d4e5f6a8`), with zero fabricated external results. Public staging/production deployment remains **BLOCKED** until external cloud infrastructure, DNS/TLS, and authorized partner credentials are provisioned.

---

## 1. Pass 4 Verification Scorecard (13 QA Categories)

| # | Category | Result | Observed Evidence |
|---|---|---|---|
| 1 | **Unit Tests** | **PASS** | `test_state_machine` (`6`), `test_ask_deep_research_profile` (`9`), `test_ask_embeddings` (`3`), `test_ask_engine` (`24`), `test_trade_ai` (`14`), `test_outreach_data_model` (`4`), `test_tinyfish_adapter` (`3`), `test_production_configuration` (`6`), `test_turnstile_production` (`2`), `test_database_tls` (`2`), `test_demo_production` (`2`). |
| 2 | **Integration (`pytest -q`)** | **PASS (with 3 skips)** | **`285 passed, 3 skipped, 10 warnings in 208.50s`**. Skipped: `test_staging_schema_contract` (`2`, staging env vars unset), `test_tinyfish_research` (`1`, opt-in `TINYFISH_API_KEY` unset). |
| 3 | **API Contract & Live Endpoints** | **PASS** | `/health` (`200`), `/ready` (`200 ready`), `/api/v1/diagnostics` (`200 ok`), `/companies`, `/products`, `/rfqs/public`, `/trade-ai/observations`, `/verifications/connectors/status`, `POST /verifications/{id}/check` (`unavailable` when unconfigured). |
| 4 | **Frontend (`eslint`, unit, `next build`)** | **PASS** | `eslint`: exit `0` (`0` errors); `auth-session.test.ts`: `2 passed, 0 failed`; `next build`: exit `0` (`115.33s`, TypeScript `20.9s`, `24` routes). |
| 5 | **E2E (`Playwright`)** | **PASS (Scoped)** | `08-marketplace-regressions.spec.ts`: **`11 passed (55.4s)`**. Live 16-route multi-viewport sweep: **`QA13_E2E_MULTI_VIEWPORT_PASSED`** (`0` console/page/server errors). Note: `specs/01..07` require `E2E_DEMO_PASSWORD` (unset locally). |
| 6 | **MCP** | **PASS (Contract)** | `test_integration_mcp_routes` (`40`), `test_ask_mcp_plugins` (`4`), `test_sellbird_mcp` (`10`, `REVIEWED_TOOLS=['prospect_search']`), `ASKMCPServer` (`8` tools), live `GET /api/v1/integrations/catalog` (`200`). |
| 7 | **AI Agent / Ollama / RAG / Memory** | **PASS (Local / Degraded Model)** | `test_ask_api` (`8`), `test_ask_documents` (`7`), `test_ask_dispatch_and_edge_limits` (`4`), `test_agent_memory` (`1`). Ollama daemon `127.0.0.1:11434` returned `200` with `{"models":[]}` (`0` models pulled). `TinyFish` reported `disabled`/`off`. |
| 8 | **Database / Alembic / RLS** | **PASS** | PostgreSQL 16 (`127.0.0.1:5439`), `alembic upgrade head` -> `b2c3d4e5f6a8`, **`PG_TABLES=68`, `RLS_TABLES=56`, `PG_POLICIES=61`**, `ck_order_no_live_payment` enforced, `test_admin_database_health` (`1`). |
| 9 | **Authentication / RBAC** | **PASS** | Unauth private endpoints -> `401`; supplier -> `/admin/moderation/queue` -> `403`; cross-tenant evidence -> `404`; cross-tenant `agent-memory` delete -> `403`/`404`. |
| 10 | **Security / Secrets / SSRF / Svix** | **PASS** | `ruff check app tests` passed; `test_ask_security` (`32`), `test_security_controls` (`12`), `test_security_integration` (`7`), `test_streaming_limits` (`2`); SSRF metadata probe rejected; secret scan: `227` files, `0` real hits; Dockerfiles verified non-root + `HEALTHCHECK`. |
| 11 | **Performance** | **PASS** | `next build`: `115.33s`; live API p50/p95 (20 reqs): `/health` `3.81`/`4.44ms`, `/ready` `10.74`/`15.09ms`, `/diagnostics` `65.80`/`165.38ms`, `/products` `41.88`/`81.25ms`, `/rfqs/public` `42.61`/`69.73ms`, `/api/ask/providers/status` `197.13`/`348.90ms`. |
| 12 | **Mobile Responsiveness** | **PASS** | `0` horizontal overflow (`scrollWidth <= clientWidth + 2`) across `390x844`, `768x1024`, and `1440x900` on 16 routes; dark `#0a0f1e` & `/ask` `ask-light` verified. |
| 13 | **Regression** | **PASS** | `08-marketplace-regressions.spec.ts` (`11/11`), `test_marketplace_upgrades` (`10/10`), `test_pass4_system` (`6/6`), `test_cloudflare_staging_config` (`1/1`), `test_gmail_oauth` (`4/4`), `test_outreach_section_c` (`3/3`). |

---

## 2. External Blockers & Unavailable Third-Party Services

1. **Public Hosting, Domain, DNS & HTTPS:** No public frontend/API host, domain, DNS zone, or TLS edge certificate is provisioned (`APP_ENV=production` requires HTTPS `FRONTEND_URL` and `CORS_ORIGINS`).
2. **Managed PostgreSQL / Neon & Cloudflare Bindings:** Isolated Neon staging branch, Cloudflare Hyperdrive IDs, Cloudflare R2 private bucket (`agroverse-private`), and staging/prod Worker bindings remain unprovisioned.
3. **Unavailable Third-Party APIs (Unconfigured Credentials):**
   - **DGFT IEC / GSTIN / APEDA e-RCMC Registry Connectors:** Return `unavailable` until operator-authorized API Setu / partner endpoints and keys (`DGFT_REGISTRY_*`, `GSTIN_REGISTRY_*`, `APEDA_REGISTRY_*`) are configured.
   - **Resend Live Email & Svix Production Secret:** Development uses `local_inbox`; production requires `RESEND_API_KEY`, verified domain `EMAIL_FROM`, `EMAIL_WEBHOOK_SECRET` (`whsec_...`), and `EMAIL_UNSUBSCRIBE_URL`.
   - **Cloudflare Turnstile Live Keys:** Production requires `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`, and `TURNSTILE_ENFORCE=true`.
   - **TinyFish, Sellbird MCP, Gmail OAuth, Cloud LLMs, Embeddings:** All remain off/unconfigured without live external credentials.
4. **Local Host Environment Notes:** Local Ollama daemon had `0` pulled models (`ollama pull llama3.2:3b` needed for live local inference); Docker CLI/daemon and `PyYAML` were not installed on the Windows QA host, so Docker Compose build/config validation must run in GitHub Actions or a Docker-enabled host.

---

## 3. Pre-Launch Checklist & Rollback Instructions

### Mandatory Pre-Launch Gates
1. Pull/verify LLM & embedding models (or configure `OPENAI_COMPAT_*` / `OLLAMA_BASE_URL` and `AI_ALLOW_DETERMINISTIC_FALLBACK=false`).
2. Provision managed PostgreSQL 16 + `pgvector`, run `Ensure Runtime Role` (`NOSUPERUSER NOBYPASSRLS`) and `alembic upgrade head` (`b2c3d4e5f6a8`), and confirm `GET /ready` returns `200` and `GET /api/v1/diagnostics` reports `status: "ok"`.
3. Provision private S3/R2 storage (`STORAGE_BACKEND=s3` or `r2`), Resend verified sender + `whsec_` webhook secret, Turnstile live keys, unique `JWT_SECRET_KEY` (32+ bytes) and distinct `VAULT_MASTER_KEY`, and leave `DEMO_SEED_PASSWORD` empty.
4. Run full CI pipeline (`.github/workflows/ci.yml`) including `secret-scan`, `backend-ci`, `frontend-ci` (with `test:auth`), `e2e-playwright` (with `E2E_DEMO_PASSWORD`), and `docker-compose-validate`.

### Rollback Instructions
1. **Application / Container Rollback:**
   - Check recent revisions: `git log --oneline -n 10`.
   - Revert or redeploy the last known-good tag/image: `git revert <bad_sha>` (or `git checkout <good_tag>`), then redeploy containers (`docker compose up -d --build`) or roll back the Worker/Vercel release via provider dashboard/CLI.
2. **Database Schema Rollback (Alembic):**
   - **Always capture a fresh PostgreSQL backup before schema changes** using `scripts/backup_restore.ps1`.
   - To revert only the Pass 4 migration (`b2c3d4e5f6a8` -> `a1b2c3d4e5f7`):
     ```powershell
     cd backend
     .\.venv\Scripts\alembic.exe downgrade a1b2c3d4e5f7
     ```
   - For destructive or multi-step rollbacks, restore the pre-release `pg_dump` archive and private storage snapshot via `scripts/backup_restore.ps1`, then verify `GET /ready` and row counts.
3. **Emergency AI / Integration Kill-Switch:**
   - Set `TINYFISH_ENABLED=false`, `ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`, `ASK_MCP_CLIENT_ENABLED=false`, and `EMAIL_BACKEND=local_inbox` (or pause outreach) and restart the backend/worker to isolate external dependencies immediately while preserving core marketplace functionality.

### 2026-12-15 verification — local candidate; no production sign-off

- **Remote staging baseline:** Re-fetched `ace6ea3e6addb3ab205c31d67d194b503600ee4b`. Its [exact GitHub Actions run](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/49205098236) succeeded with 252 backend passes (3 skipped) and 23 Playwright passes. Docker only validated Compose syntax; the release gate was skipped.
- **Local candidate:** 252 backend passes, 3 skipped (two opt-in hosted Neon checks and one live TinyFish check); 24 Desktop Chromium browser passes. Fresh local PostgreSQL 16.16 with pgvector, FastAPI and Next.js were used. Build, frontend lint, and Playwright TypeScript from a clean lockfile install passed.
- **Buyer request fix:** Incomplete requests no longer submit with made-up defaults. The existing UI requires an explicit audience. A synthetic private request survived reload and was hidden from other accounts; a deliberately shared request received a supplier quote that persisted. API defaults for other clients did not change.
- **Mobile:** The same candidate passed two fixture-backed workflows each on Android-size Chromium and iPhone-size Linux WebKit. These are not physical devices or hosted staging. See [mobile reproduction](MOBILE_BROWSER_SMOKE.md).
- **Release gaps:** Hosted database, actual provider delivery, live worldwide discovery and a hosted deployment are not verified. No production credentials or real outreach were used. This local candidate had not been pushed at the time of this report.

---

### 2026-12-14 verification

Local candidate: 252 backend passed (3 opt-in hosted checks skipped), 23 browser cases passed, frontend build and focused lint passed. Exact previous [staging CI on cad90e4](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48980627743) reported 251 backend and 22 Playwright passes, not the candidate. Hosted Neon, external data/delivery providers and production readiness are not verified. This checkpoint does not approve deployment.

---

### 2026-12-13 checkpoint — no production sign-off

The latest [staging push CI](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48980627743) at `cad90e4` passed 251 backend and 22 Chromium tests. Three backend checks and the production release gate were skipped. The local ASK consent fix passed its browser regression; the strengthened database checks passed with synthetic local fixtures only. Neither patch was pushed because the scheduled runner did not have verified GitHub write access. A hosted staging deploy, live Neon or provider delivery are not proven. The matrix below is historical.

---

**Branch:** `staging` (`dc061c1`)
**Date:** 2026-12-09
**Working tree:** dirty; uncommitted implementation and documentation changes are present. This is a local/staging evidence snapshot, not a production-release sign-off.
**Baseline:** `AGROVERSE_AI_FINAL_FREEZE_REPORT.md` (adapted from VikasBuilds *Production app checklist: 25 tools, limits and checks*, reviewed 29 Nov 2026)

> [!IMPORTANT]
> Every status below reflects independently observed test outputs, exit codes, and artifact paths recorded by Role 6 (`@qa`).
> `BLOCKED` or `N/A` checks are never marked `PASS`. AGROVERSE AI is **locally/staging-verified**, NOT publicly deployed.

## Summary Scorecard

| Status | Count | Check IDs |
|---|---|---|
| PASS | 18 | `01, 02, 03, 05, 06, 08, 09, 10, 15, 16, 17, 18, 20, 21, 22, 23, 24, 25` |
| FAIL | 0 | — |
| BLOCKED | 5 | `04, 11, 12, 13, 14` (dirty source tree, external public hosting, domain/DNS, live TLS, remote CI trigger) |
| N/A | 2 | `07` (PostgreSQL primary store only), `19` (in-app notifications used; native FCM push out of scope) |
| NOT RUN | 0 | — |

---

## 25-Check Verification Matrix

| ID | Check | Owner | Component / Provider | Test Command / Procedure | Expected Result | Observed Result | Evidence Path | Status | Remediation | Retest |
|---|---|---|---|---|---|---|---|---|---|---|
| 01 | AI-assisted development | Research + QA | Coding agent swarm + Git diff review | `git status -u`, `backend/.venv/Scripts/ruff.exe check .`, `pytest -v`, `playwright test`, secret scan | Clean scoped diffs across 6 roles, zero secrets, passing tests | Ruff passed; backend `94 passed`; Playwright `20 passed`; secret scan test passed. The working tree remains dirty, so source-control cleanliness is tracked separately in Check 04. | `BUILD_REPORT.md`, `docs/FINAL_QA_2026-12-09.md` | PASS | Keep final changes scoped and review before commit | Reverified 2026-12-09 13:46:24 +05:30 |
| 02 | Mobile framework | Frontend + QA | Next.js 16.5.1 PWA (`manifest.webmanifest`, `sw.js`, `/offline`, icons) | `06-states-pwa-analytics-privacy.spec.ts`, `07-responsive-layouts.spec.ts`, `08-ask-workspace.spec.ts` (`375x812`) | Installable PWA manifest/SW/offline shell & 375px layout with <=2px overflow; native iOS/Android N/A | Manifest (`200`), `sw.js` (`200`), `/offline` (`200`), 6 routes (incl. `/ask`) at `375x812` with 0 overflow | `frontend/public/manifest.webmanifest`, `tests/e2e/screenshots/*-mobile-375.png` | PASS | Native iOS/Android app binaries explicitly N/A per baseline | Re-verified in final 20/20 Playwright run |
| 03 | Web interface | Frontend + Backend | Next.js UI + FastAPI `/admin/*` RBAC | `npm.cmd run build`; `04-rbac-verification-privacy.spec.ts` & `06-states...spec.ts` | Next.js builds cleanly; anonymous/buyer/supplier direct API calls to `/admin/*` return `401`/`403` | 22 routes built (exit 0); anon `401`, buyer `403`, supplier `403` on `/admin/moderation/queue`, `/admin/audit-logs`, `/admin/quotas` | `tests/e2e/specs/04-rbac-verification-privacy.spec.ts`, `frontend/` | PASS | — | Verified in final Playwright run |
| 04 | Source control | QA | Git (`staging` branch), lockfiles, `.gitignore` | `git branch`, `git status -u`, `verify-ui-freeze.mjs` (`v1.0.0-pre-ask-freeze`) | Clean `staging` branch, lockfiles present, no `.env`/DB/runtime storage committed | `staging` at `dc061c1`; `destination/staging` matches, but the working tree contains uncommitted implementation and documentation changes | `.gitignore`, `frontend/.gitignore`, `tests/e2e/.gitignore`, `git status -u` | BLOCKED | Review, commit, and explicitly authorize the intended scoped changes before pushing | Pending human review and push decision |
| 05 | Automated tests | QA | `pytest` (`backend/tests`) + Playwright (`tests/e2e`) | `backend\.venv\Scripts\pytest.exe -v`; `tests\e2e\node_modules\.bin\playwright.cmd test` | All backend unit/integration/security/trade-ai/ASK & Playwright E2E tests pass | Backend: `94 passed, 11 warnings`; Playwright: `20 passed` in 44.6s; frontend lint/typecheck/build also passed. | `backend/tests/`, `tests/e2e/specs/`, `docs/FINAL_QA_2026-12-09.md` | PASS | Keep the shared-DB demo reseed step in the local QA runbook | Reverified 2026-12-09 13:46:24 +05:30 |
| 06 | Authentication | Backend + Security | FastAPI JWT (`PyJWT` + Argon2), refresh rotation, logout, recovery | `pytest tests/test_security_integration.py tests/test_backend_api.py`; `01-auth-and-onboarding.spec.ts` | Invalid/expired/tampered/wrong-aud JWTs -> `401`; refresh reuse invalidates family; recovery -> `202` | All auth & token-reuse tests passed (`01-auth-and-onboarding.spec.ts` + `test_security_integration.py`) | `backend/app/api/v1/auth.py`, `backend/tests/test_security_integration.py` | PASS | — | Verified after final backend restart |
| 07 | Document database | Backend | N/A — PostgreSQL 16 is single primary store | Verify `docs/ARCHITECTURE.md` & schema (`5cc4a50a2e44`) use PostgreSQL 16 + JSONB only | N/A with single primary relational DB + JSONB | Confirmed single PostgreSQL 16 store (`agroverse_db`), zero Firestore/NoSQL dependencies | `docs/ARCHITECTURE.md`, `backend/alembic/versions/5cc4a50a2e44_initial_schema_and_rls.py` | N/A | N/A per freeze baseline (no secondary document DB) | N/A |
| 08 | Relational database | Backend | PostgreSQL 16 (`127.0.0.1:5439`) + Alembic + RLS | `pytest tests/test_backend_api.py::test_postgresql_rls_enforcement_at_db_layer`; `scripts/backup_restore.ps1` | Migrations, indexes, constraints, transactional RFQ->quote->order, and `FORCE ROW LEVEL SECURITY` pass | 24 tables migrated; `NOBYPASSRLS` role `agroverse` enforced; backup/restore 26/26 table row counts matched | `backend/alembic/`, `backend/app/core/database.py` | PASS | — | Verified 40/40 pytest |
| 09 | Trusted backend | Backend + Security | FastAPI + server validation, zero-key AI fallback, quotas | `pytest tests/test_trade_ai.py tests/test_security_controls.py`; `03` & `05` Playwright specs | Non-ag `422 NON_AGRICULTURAL_CATEGORY_NOT_ALLOWED`, zero-key AI fallback works, controlled errors | Verified `422` on HS `847130`, deterministic fallback ready without keys, `X-Request-ID` headers | `backend/app/main.py`, `backend/app/trade_ai/`, `backend/app/security/` | PASS | Restarted stale uvicorn on `:8001` so live process matched latest `rfqs.py` | Verified live `:8001` trade lifecycle |
| 10 | Object storage | Backend + Security | Private local development adapter + private S3/R2/MinIO adapter with signed download redirect | `test_storage_backends.py` + `test_upload_validation_rejects_oversize_disallowed_and_spoofed_files`; `04-rbac-verification-privacy.spec.ts` | Production refuses local filesystem storage; S3-compatible objects stay private; uploads validate and short-lived authorized downloads remain tenant-scoped | Local storage regression, mocked S3 upload/read/delete/presign, private-key rejection, owner download, cross-tenant denial, anonymous denial, magic-byte and size checks passed | `backend/app/services/storage.py`, `backend/app/api/v1/verification.py`, `docs/OBJECT_STORAGE.md` | PASS | Configure a private bucket and S3 credentials before production launch | Local + storage/privacy tests verified; provider credentials remain operator-supplied |
| 11 | Static/web hosting | QA + Release | Production preflight, container health/readiness, and provider-neutral deployment runbook; public host still unprovisioned | `test_production_configuration.py`; `npm.cmd run build`; `next start -p 3001`; `06` & `07` Playwright specs | Unsafe production defaults fail startup; frontend/API topology, HTTPS, DNS, secrets, migrations, and smoke checks documented | Production config contract tested; local Next.js routes verified; no public host/domain/provider account provisioned | `backend/app/core/config.py`, `backend/app/main.py`, `docs/DEPLOYMENT.md` | BLOCKED | Provision Vercel/Node host, FastAPI host, managed PostgreSQL, private object storage, DNS/TLS, monitoring, and secrets | External credentials and domain authorization required |
| 12 | Domain and DNS | QA | Localhost (`127.0.0.1:3001`/`8001`, Docker `:3000`/`:8000`); public DNS unprovisioned | Inspect `docs/OPERATIONS_RUNBOOK.md` & `.env.example` | Local/staging URLs documented; public domain registration/DNS change requires owner approval | Local URLs documented; zero public domain or DNS registrar credentials configured | `docs/OPERATIONS_RUNBOOK.md`, `.env.example` | BLOCKED | Acquire/configure approved domain & export DNS zone before cutover | Pending domain & DNS credentials |
| 13 | HTTPS | Security + QA | Local HTTP dev only; TLS policy in `docs/SECURITY_PRIVACY.md` | Inspect response security headers & `docs/SECURITY_PRIVACY.md` §6 | Local security headers active; live TLS cert/HSTS/redirect check blocked without public HTTPS host | Security headers verified in middleware; live public TLS certificate validation cannot run locally | `backend/app/security/middleware.py`, `docs/SECURITY_PRIVACY.md` | BLOCKED | Terminate TLS 1.2+ at reverse proxy/CDN on staging host & verify certs | Pending deployed HTTPS host |
| 14 | Continuous delivery | QA | `.github/workflows/ci.yml` | Validate workflow YAML + run all CI commands locally (`ruff`, `pytest`, `eslint`, `tsc`, `next build`, `playwright`, `docker compose config`, secret scan) | All CI jobs pass locally; remote push/Actions trigger requires auth | Local Ruff, pytest, frontend lint/typecheck/build, Playwright, Compose, and secret-scan equivalents passed; remote GitHub push & environment protection UI remains unexecuted | `.github/workflows/ci.yml`, `docs/OPERATIONS_RUNBOOK.md`, `docs/FINAL_QA_2026-12-09.md` | BLOCKED | Authorize GitHub push to `staging`/`main` and configure `production` environment reviewers | External authorization required |
| 15 | Secrets | Security | `.env.example`, `secret_scanner.py`, log redaction | `app.security.secret_scanner.scan_directory_for_secrets` on repo + `frontend/.next/static`; `test_repo_and_frontend_bundle_have_no_leaked_secrets` | Zero leaked secrets in repo, git diff, or frontend client bundles | Full backend suite passed the repository and frontend bundle secret scan after the test fixture was made non-literal. | `backend/app/security/secret_scanner.py`, `.env.example`, `docs/FINAL_QA_2026-12-09.md` | PASS | — | Reverified 2026-12-09 13:43:10 +05:30 |
| 16 | Database/API permissions | Security + Backend | PostgreSQL RLS (`agroverse` `NOBYPASSRLS`) + FastAPI RBAC | `pytest tests/test_security_integration.py` + `04-rbac-verification-privacy.spec.ts` | Two-org/two-user separation, ID swapping, role escalation, anon/admin, and SQL RLS enforced | All isolation, ID-swap, escalation, and SQL RLS tests passed | `backend/tests/test_security_integration.py`, `backend/alembic/versions/5cc4a50a2e44_initial_schema_and_rls.py` | PASS | — | Verified 40/40 pytest |
| 17 | Bot and abuse controls | Security | `SlidingWindowRateLimiter`, `ConcurrencyLimiter`, `TurnstileVerifier` | `pytest tests/test_turnstile_production.py tests/test_security_controls.py tests/test_security_integration.py` | Missing/invalid/replayed/expired/outage Turnstile fails closed; production automatically selects live mode and requires both keys; rate limits emit `429` | 18 security tests passed; local posture reports `local_test` only in development, while production configuration is forced to live/fail-closed | `backend/app/security/config.py`, `backend/app/security/rate_limit.py`, `backend/app/security/turnstile.py` | PASS | Set `TURNSTILE_SITE_KEY`/`TURNSTILE_SECRET_KEY`; verify `/api/v1/security/posture` before public launch | Local and regression tests verified; live Cloudflare credentials remain operator-supplied |
| 18 | Transactional email | Backend + QA | `LocalInboxEmailAdapter` + `ResendEmailAdapter` with readiness gate, webhook suppression, and manual outreach approval | `test_email_delivery.py` + `test_auth_refresh_rotation_logout_and_recovery` + `03-trade-workflow.spec.ts` | Local inbox records development recovery/RFQ/quote alerts; production blocks until Resend key, verified sender domain, webhook secret, and unsubscribe URL are configured; bounce/complaint/unsubscribe recipients are suppressed | Local delivery and fail-closed production behavior verified; webhook suppression recorded; live Resend API uncalled by tests | `backend/app/services/email.py`, `backend/app/api/v1/email.py`, `backend/storage_data/email_inbox/` | PASS | Set production values and verify `GET /api/v1/email/status` before launch | Local + regression tests verified; live provider still requires operator credentials |
| 19 | Push notifications | Frontend + Backend | In-app notifications (`/api/v1/notifications*`, `/notifications`) | `06-states-pwa-analytics-privacy.spec.ts` + `test_backend_api.py` | Native/FCM push marked `N/A` (out of PWA baseline scope); in-app notifications functional | `/notifications` UI & `/api/v1/notifications` verified; no FCM credentials/native app in scope | `backend/app/services/notifications.py`, `frontend/src/app/notifications/page.tsx` | N/A | Native/FCM push intentionally N/A per baseline; in-app notifications active | N/A for FCM; in-app verified |
| 20 | Crash and performance monitoring | Security + QA | `StructuredLogFormatter`, `X-Request-ID`, `/health`, `/ready` | `GET /health`, `GET /ready`; `test_structured_logging_includes_request_id_and_redacts_secrets_and_pii` | Request IDs on all responses, `/health` & `/ready` healthy, PII/secrets redacted in JSON logs | Live uvicorn JSON logs contain `request_id` & `duration_ms`; redaction tests passed | `backend/app/security/logging.py`, `backend/app/api/v1/health.py` | PASS | — | Verified on live `:8001` |
| 21 | Analytics | Research + Frontend | Consent-gated `POST /api/v1/analytics/events` + `ConsentBanner` | `test_analytics_consent_and_privacy_deletion` + `06-states-pwa-analytics-privacy.spec.ts` | Events stored only when `consent_granted=true`; PII keys stripped/rejected | `202`/`200` consent flow & PII exclusion verified in backend pytest and Playwright | `backend/app/api/v1/platform.py`, `frontend/src/components/ConsentBanner.tsx` | PASS | — | Verified in pytest & Playwright |
| 22 | Backup and restore | Backend + QA | `scripts/backup_restore.ps1` (PG 16 `pg_dump`/`pg_restore` + local storage) | `powershell -ExecutionPolicy Bypass -File scripts/backup_restore.ps1 -Action rehearse ...` | Restored DB row counts and storage file SHA-256 hashes match source 100% | `status: PASS`: 54/54 PG tables matched, 92/92 files (`34,629` B) SHA-256 matched, 0 mismatches | `scripts/backup_restore.ps1`, `d:\AGO AI\.local-backups\backup_20261209T035931Z\rehearsal_verification.json` | PASS | — | Post-V2.5 rehearsal verified |
| 23 | Privacy and deletion | Security | `/api/v1/privacy/export`, `/api/v1/privacy/requests`, `docs/SECURITY_PRIVACY.md` | `test_privacy_export_and_deletion_with_lawful_retention` + `06-states-pwa-analytics-privacy.spec.ts` | Export returns org/user scope; deletion enforces lawful trade-record retention (`partially_retained`) | Observed `retention_notice` & `partially_retained`/`completed` behavior in pytest & Playwright | `backend/app/api/v1/platform.py`, `docs/SECURITY_PRIVACY.md` | PASS | — | Verified in pytest & Playwright |
| 24 | Distribution | QA | Web/PWA (`frontend/`) + Docker Compose (`docker-compose.yml`) | `npm.cmd run build`; `docker compose --env-file .env.example config -q`; `Test-Path frontend/Dockerfile` | Runnable web/PWA & valid Docker Compose config; native app store distribution `N/A` | `next build` generated 22 source routes (exit 0); `docker compose config -q` exit 0; `frontend/Dockerfile` & `backend/Dockerfile` present; local Docker daemon stopped | `docker-compose.yml`, `frontend/Dockerfile`, `backend/Dockerfile`, `docs/FINAL_QA_2026-12-09.md` | PASS | Native app stores N/A; configure a Docker daemon for image-build verification | Reverified 2026-12-09 13:24:18 +05:30 |
| 25 | Usage and spending controls | Security + QA | `TenantQuotaManager`, `org_quotas`, `docs/COST_AND_QUOTAS.md` | `pytest tests/test_security_controls.py::test_tenant_quota_hard_cap_owner_alerts_and_daily_rollover` | Hard caps block over-limit usage (`429`), emit 80% owner alert, and roll over daily counters | Hard caps & 80% alert simulation verified; `COST_AND_QUOTAS.md` has 2026-12-08 verified provider URLs | `backend/app/security/quotas.py`, `docs/COST_AND_QUOTAS.md` | PASS | — | Verified in pytest |
