# AGROVERSE AI — Final Build & QA Verification Report (V2.5 ASK Baseline)

**Date:** 2026-12-09
**Git Branch:** `staging`
**HEAD:** `dc061c1` (`Complete ASK model selection and local synthesis flow`)
**Remote:** `destination/staging` points to the same `dc061c1`; the working tree is dirty with uncommitted implementation and documentation changes. No push was performed for those changes.
**Remotes:** `destination` (`https://github.com/shandilyaa349-cmd/AGROVERSE-AI-.git`), `origin` (`https://github.com/Aman678317/Aggro-AI`)
**Baseline:** `AGROVERSE_AI_FINAL_FREEZE_REPORT.md` + `AGROVERSE_AI_FINAL_FREEZE_REPORT_V2_5_EXTENSIBLE_ASK.md`

---

## 1. Executive Summary: Live vs. Demo vs. Blocked Functions

| Classification | Scope & Observed State |
|---|---|
| **Live (Local / Staging Verified)** | **Core Marketplace (`/api/v1/*` + Next.js 16.5.1 PWA):** FastAPI (`http://127.0.0.1:8001/api/v1`) + PostgreSQL 16 (`127.0.0.1:5439`, 52+ tables across 2 Alembic migrations with `FORCE ROW LEVEL SECURITY`), Next.js (`http://127.0.0.1:3001`, 22 routes), JWT auth + refresh rotation + logout revocation, 10-category ag-only enforcement (`422`), product/company discovery + filters + formula-safe CSV export, RFQ -> `@trade-ai` matching -> quote -> inquiry/messaging -> agreed order -> manual shipment milestone, private verification evidence upload + short-lived download tokens, admin moderation queue, notifications, consent-gated non-PII analytics, privacy export/deletion with lawful retention, hard per-org quotas, rate limiting, Turnstile local test adapter.<br>**V2.5 ASK (`/ask` + `/api/ask/*` + `/api/v1/integrations/*`):** Persistent single-route `/ask` workspace (`ASK — by Aman Shandilya`) with English/Hindi/Hinglish planner (`llama3.2:3b` Ollama default + zero-key deterministic fallback), 6 runtime research roles, 7 ASK tools + `Auto` mode, `text/event-stream` SSE with `Last-Event-ID` reconnect, SSRF-guarded Fetch (batch cap 10, 5 MiB cap, prompt-injection fencing) & Playwright Browser preview, persistent Monitors with SHA-256 diffing, schema-validated Datasets with formula-safe CSV/XLSX/JSON export, Fernet-encrypted Vault & Browser Profiles, disabled-by-default Section 7 Integration Catalog + `agroverse.plugin.v1` isolated subprocess runner + bidirectional MCP (`ask_*` 8 tools + allowlisted stdio client), and verified isolated backup/restore rehearsal. The fresh UI-freeze gate is partial because the working tree contains frontend edits awaiting review. |
| **Demo (`is_demo = true` Isolated Fixtures)** | Development/staging fixtures include India-first suppliers, an international buyer, demo products, RFQs, quotes, and orders. Records render explicit `DEMO` badges and are filterable via `include_demo=false`. Demo credentials are generated or supplied through environment variables for local QA and are not published here or permitted in production. |
| **Explicitly Non-Live / Not Implemented (Per Baseline)** | Live payment processing / escrow (`is_live_payment_enabled=false`, explicit disclaimer in UI & API), live customs/freight APIs, automated external calls / bulk unsolicited outreach, and native iOS/Android app store binaries. |
| **Blocked (External Infra / Credentials Absent)** | Public web hosting deployment (Check #11), public domain & DNS provisioning (Check #12), live public TLS/HTTPS certificate validation (Check #13), live GitHub Actions execution (Check #14), live Docker image build because Docker Desktop is not running, and live external APIs requiring operator credentials (`RESEND_API_KEY`, live `TURNSTILE_SECRET_KEY`, `UN_COMTRADE_API_KEY`, paid LLM key; FAOSTAT `fenixservices` HTTP 521, ITC Trade Map HTTP 403, MCA/e-NAM timeouts). The remote `destination/staging` branch is current at `dc061c1`; only the dirty working-tree changes are not pushed. |

---

## 2. Frozen Requirement Matrix (`REQ-01` – `REQ-20`)

| Req ID | Requirement | Status | Verification Evidence |
|---|---|---|---|
| `REQ-01` | Agriculture-only 10-category taxonomy & HS validation (`422` on non-ag) | **PASS (Live)** | `test_agriculture_category_unit_validation`, `test_agriculture_hs_validation_accepts_lawful_agri_and_rejects_non_agri`, Playwright `03` |
| `REQ-02` | India-first suppliers, global buyers, free core discovery/RFQs/messaging | **PASS (Live)** | `GET /api/v1/companies`, `/products`, `/rfqs`, `/inquiries`; Playwright `02` & `03` |
| `REQ-03` | Original responsive UI/PWA (warm light palette: `#f7f6f1` canvas, `#fffefa` paper, `#254b35` primary, `#c18328` accent; zero Alibaba branding) | **PASS (local build)** | `frontend/` lint and typecheck exit 0; `next build` generated 22 routes. Previous Playwright `02`, `06`, `07` evidence is historical; see `docs/FINAL_QA_2026-12-09.md`. |
| `REQ-04` | Product search filters + formula-safe CSV shortlist export | **PASS (fresh local QA)** | Fresh backend suite passed `test_catalog_search_non_ag_enforcement_and_safe_csv`; Playwright `02` also passed. |
| `REQ-05` | Onboarding, org membership, JWT auth, refresh rotation, logout, recovery & RBAC | **PASS (Live)** | `test_auth_refresh_rotation_logout_and_recovery`, `test_jwt_rejects_invalid_expired_tampered_and_wrong_audience`, Playwright `01` |
| `REQ-06` | Public vs private field projection & PostgreSQL RLS | **PASS (Live)** | `test_postgresql_rls_enforcement_at_db_layer`, `test_ask_api_rls_sse_dataset_vault_and_integration_isolation`, Playwright `02` & `04` |
| `REQ-07` | Full trade workflow (`RFQ -> match -> quote -> inquiry -> order -> shipment`) with non-live disclaimer | **PASS (Live)** | `test_full_trade_workflow_and_cross_tenant_isolation`, Playwright `03-trade-workflow.spec.ts` |
| `REQ-08` | Verification (`IEC_DGFT`, `GSTIN`, `APEDA_ERCMC`), private storage & short-lived download tokens | **PASS (Live)** | `test_verification_evidence_privacy_and_admin_rbac`, `test_verification_evidence_privacy_cross_tenant_download_and_upload_limits`, Playwright `04` |
| `REQ-09` | Authorized trade data adapters & zero-key AI fallback | **PASS (Live + Manual/Fallback)** | `test_trade_ai.py` (`13/13`), Playwright `05-trade-ai-outreach.spec.ts` (`docs/DATA_SOURCES.md`, `docs/AI_ADAPTERS.md`) |
| `REQ-10` | User-controlled outreach drafts with explicit manual approval gate | **PASS (Live)** | `test_outreach_requires_manual_approval_and_blocks_bulk_or_opt_out`, Playwright `05` |
| `REQ-11` | Isolated & clearly badged `is_demo` fixtures (`include_demo=false` filter) | **PASS (local guard)** | `backend/app/services/seed.py`, production demo seed/login/registration guards, and prior Playwright discovery evidence. Current full suite still has a rate-limit interaction in the production registration test. |
| `REQ-12` | In-app notifications, provider-gated transactional email, consent-only analytics & privacy export/deletion | **PASS (local/provider gate)** | Email delivery/suppression tests, analytics consent tests, and privacy export/deletion tests. Live provider delivery remains credential-gated. |
| `REQ-13` | Strict UI/UX Freeze (Section 0) across 10 frozen routes | **PARTIAL** | Fresh gate captured 30 screenshots with zero overflow but detected expected existing frontend edits in the dirty worktree; review/finalize the frontend diff before declaring the freeze complete. |
| `REQ-14` | One stable `/ask` workspace (`Auto`, `Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`) | **PASS (Live)** | `frontend/src/app/ask/page.tsx`, Playwright `08-ask-workspace.spec.ts` (`375/768/1440px` + Hinglish prompt) |
| `REQ-15` | Local-first zero-key ASK runtime (Ollama `llama3.2:3b` + deterministic fallback + SSE `Last-Event-ID`) | **PASS (targeted evidence)** | `test_ask_engine.py`, `test_ask_api.py`, and previous Playwright `08-ask-workspace.spec.ts`; current full-suite result is recorded below. |
| `REQ-16` | Field-level evidence, Section 5.7 registry checks & transparent lead scoring (no fake leads) | **PASS (Live)** | `test_registry_provider_dataset_export_and_monitor_diff`, `docs/DATA_SOURCES.md` |
| `REQ-17` | Persistent Monitors & Schema-validated Datasets (`CSV`/`XLSX`/`JSON` formula-safe export) | **PASS (Live)** | `test_ask_datasets_monitors_vault_and_browser_ssrf`, Playwright `08-ask-workspace.spec.ts` |
| `REQ-18` | Permitted Browser sessions & Fernet-encrypted Vault/Profiles | **PASS (Live)** | `test_vault_encryption_key_rotation_and_masking`, `test_ask_api_rls_sse_dataset_vault_and_integration_isolation`, Playwright `09` |
| `REQ-19` | Optional Section 7 Plugins, Integrations & Bidirectional MCP (flags OFF by default) | **PASS (Live)** | `test_ask_mcp_plugins.py` (`4/4`, real `mcp 2.3.0` stdio roundtrip), `test_section7_integrations_catalog_lifecycle_and_default_off`, Playwright `09` |
| `REQ-20` | ASK Security, SSRF, Prompt Injection & Budget Caps | **PASS (Live)** | `test_ask_security.py` (`27/27` parametrized SSRF/injection/budget/RLS checks), Playwright `09` |

---

## 3. Observed Test & Build Commands (Actual Outputs & Exit Codes)

| Check | Exact Command (Run by `@qa`) | Observed Result | Exit Code |
|---|---|---|---|
| Backend Lint | `cd backend; .\.venv\Scripts\ruff.exe check .` | `All checks passed!` | `0` |
| Backend Ruff | `cd backend; .\.venv\Scripts\ruff.exe check .` | `All checks passed` after Ruff import-only fix at 2026-12-09 13:41:46 +05:30 | `0` |
| Backend Pytest (Full Suite) | `cd backend; .\.venv\Scripts\pytest.exe -q` | `94 passed, 11 warnings in 81.62s` at 2026-12-09 13:43:10 +05:30 | `0` |
| Frontend Lint | `cd frontend; npm.cmd run lint` | `eslint` clean (0 errors, 0 warnings) | `0` |
| Frontend Typecheck | `cd frontend; .\node_modules\.bin\tsc.cmd --noEmit` | Clean (0 errors) | `0` |
| Frontend Production Build | `cd frontend; npm.cmd run build` | `next build` (Next.js 16.5.1) compiled & generated 22 source routes (`/` through `/verification`; `/_not-found` is generated) at 2026-12-09 13:24:18 +05:30 | `0` |
| UI/UX Freeze Gate | `cd tests/e2e; $env:E2E_FRONTEND_URL="http://127.0.0.1:3001"; node verify-ui-freeze.mjs` | `capturedCount: 30`, `overflowFailures: []`, `missingBaseline: []`, but `gitFreezeViolations` lists existing frontend edits at 2026-12-09 13:50:52 +05:30 | `1 (partial; review required)` |
| Playwright E2E Suite | `cd tests/e2e; $env:E2E_BACKEND_URL="http://127.0.0.1:8001"; $env:E2E_FRONTEND_URL="http://127.0.0.1:3001"; $env:E2E_DEMO_PASSWORD="<development env value>"; .\node_modules\.bin\playwright.cmd test` | `20 passed (44.6s)` at 2026-12-09 13:46:24 +05:30 across 9 spec files (`01`–`09`) + responsive screenshots (`375px`, `768px`, `1440px`) | `0` |
| Docker Compose Validation | `docker compose --env-file .env.example config -q` | Validated `postgres`, `backend`, `frontend`, and optional `searxng` profile | `0` |
| Secret Scan | `cd backend; .\.venv\Scripts\pytest.exe tests/test_ask_security.py -k secret` & `test_repo_and_frontend_bundle_have_no_leaked_secrets` | `0` leaked secrets in repo, `NEXT_PUBLIC_*`, or `frontend/.next` bundles | `0` |
| Post-V2.5 Backup & Restore Rehearsal | `powershell -ExecutionPolicy Bypass -File scripts/backup_restore.ps1 -Action rehearse -PgPort 5439 -PgUser agro_admin -PgPassword agroverse_admin_pass -SourceDb agroverse_db -RestoreDb agroverse_restore_verify -StorageDir "d:\AGO AI\Aggro-AI\backend\storage_data"` | `status: PASS` (`54/54` PG tables row-count matched; `92/92` files / `34,629` B SHA-256 matched; `0` mismatches; `backup_20261209T035931Z`) | `0` |

---

## 4. Deviations from Baseline & Notes

1. **Localhost Ports (`8001` / `3001` vs `8000` / `3000`):** Host ports `8000` and `3000` were already bound by an unrelated local process (`D:\AGG\`), so local verification servers ran on `127.0.0.1:8001` and `127.0.0.1:3001`. `docker-compose.yml` and `.github/workflows/ci.yml` retain standard `8000` and `3000`.
2. **Ollama Model Selection:** `qwen3:4b` timed out at `120s` / returned `tool_calls: null` on CPU (7.82 GB host RAM), whereas `llama3.2:3b` passed `/api/chat` tool-calling (`37.15s`) and structured JSON (`7.02s`). `llama3.2:3b` is set as default `OLLAMA_MODEL` with `qwen3:4b` selectable and deterministic fallback active.
3. **Current QA interpretation:** See `docs/FINAL_QA_2026-12-09.md`. Ruff, backend pytest (`94 passed`), frontend lint/typecheck/build, Playwright (`20 passed`), Compose validation, and local `/health`/`/ready` checks pass. The UI-freeze gate is partial because the working tree contains existing frontend edits. The working tree is dirty, so the report is a staging evidence snapshot rather than a production-release sign-off.
