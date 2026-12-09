# AGROVERSE AI — Final Build & QA Verification Report (V2.5 ASK Baseline)

**Date:** 2026-12-09
**Git Branch:** `staging` (pre-ASK freeze tag: `v1.0.0-pre-ask-freeze` at `e3c370a`)
**Remotes:** `destination` (`https://github.com/shandilyaa349-cmd/AGROVERSE-AI-.git`), `origin` (`https://github.com/Aman678317/Aggro-AI`) — local commits only; **NOT pushed**
**Baseline:** `AGROVERSE_AI_FINAL_FREEZE_REPORT.md` + `AGROVERSE_AI_FINAL_FREEZE_REPORT_V2_5_EXTENSIBLE_ASK.md`

---

## 1. Executive Summary: Live vs. Demo vs. Blocked Functions

| Classification | Scope & Observed State |
|---|---|
| **Live (Local / Staging Verified)** | **Core Marketplace (`/api/v1/*` + Next.js 16.5.1 PWA):** FastAPI (`http://127.0.0.1:8001/api/v1`) + PostgreSQL 16 (`127.0.0.1:5439`, 52+ tables across 2 Alembic migrations with `FORCE ROW LEVEL SECURITY`), Next.js (`http://127.0.0.1:3001`, 22 routes), JWT auth + refresh rotation + logout revocation, 10-category ag-only enforcement (`422`), product/company discovery + filters + formula-safe CSV export, RFQ -> `@trade-ai` matching -> quote -> inquiry/messaging -> agreed order -> manual shipment milestone, private verification evidence upload + short-lived download tokens, admin moderation queue, notifications, consent-gated non-PII analytics, privacy export/deletion with lawful retention, hard per-org quotas, rate limiting, Turnstile local test adapter.<br>**V2.5 ASK (`/ask` + `/api/ask/*` + `/api/v1/integrations/*`):** Persistent single-route `/ask` workspace (`ASK — by Aman Shandilya`) under strict Section 0 UI/UX freeze (only `Navbar.tsx` modified among existing files), English/Hindi/Hinglish planner (`llama3.2:3b` Ollama default + zero-key deterministic fallback), 6 runtime research roles, 7 ASK tools + `Auto` mode, `text/event-stream` SSE with `Last-Event-ID` reconnect, SSRF-guarded Fetch (batch cap 10, 5 MiB cap, prompt-injection fencing) & Playwright Browser preview, persistent Monitors with SHA-256 diffing, schema-validated Datasets with formula-safe CSV/XLSX/JSON export, Fernet-encrypted Vault & Browser Profiles, disabled-by-default Section 7 Integration Catalog + `agroverse.plugin.v1` isolated subprocess runner + bidirectional MCP (`ask_*` 8 tools + allowlisted stdio client), and verified isolated backup/restore rehearsal. |
| **Demo (`is_demo = true` Isolated Fixtures)** | Seeded India-first suppliers (`Deccan Harvest Agro Exports [DEMO]`, `Malabar Spice & Sesame Co-op [DEMO]`), international buyer (`Al-Noor Global Foods Trading LLC (Demo)`), demo products, RFQs, quotes, and orders (`buyer.demo@agroverse.example`, `supplier.demo@agroverse.example`, `spices.demo@agroverse.example`, `admin.demo@agroverse.example`, password `DemoPass#2026!`). Rendered with explicit `DEMO` badges and filterable via `include_demo=false`. |
| **Explicitly Non-Live / Not Implemented (Per Baseline)** | Live payment processing / escrow (`is_live_payment_enabled=false`, explicit disclaimer in UI & API), live customs/freight APIs, automated external calls / bulk unsolicited outreach, and native iOS/Android app store binaries. |
| **Blocked (External Infra / Credentials Absent)** | Public web hosting deployment (Check #11), public domain & DNS provisioning (Check #12), live public TLS/HTTPS certificate validation (Check #13), remote GitHub `staging` push & live GitHub Actions workflow execution (Check #14), live Docker image build (`docker compose build` blocked locally because Docker Desktop daemon is not running; YAML validated via `docker compose config -q`), live external APIs requiring keys (`RESEND_API_KEY`, live `TURNSTILE_SECRET_KEY`, `UN_COMTRADE_API_KEY`, paid LLM key; FAOSTAT `fenixservices` HTTP 521, ITC Trade Map HTTP 403, MCA/e-NAM timeouts). |

---

## 2. Frozen Requirement Matrix (`REQ-01` – `REQ-20`)

| Req ID | Requirement | Status | Verification Evidence |
|---|---|---|---|
| `REQ-01` | Agriculture-only 10-category taxonomy & HS validation (`422` on non-ag) | **PASS (Live)** | `test_agriculture_category_unit_validation`, `test_agriculture_hs_validation_accepts_lawful_agri_and_rejects_non_agri`, Playwright `03` |
| `REQ-02` | India-first suppliers, global buyers, free core discovery/RFQs/messaging | **PASS (Live)** | `GET /api/v1/companies`, `/products`, `/rfqs`, `/inquiries`; Playwright `02` & `03` |
| `REQ-03` | Original responsive UI/PWA (`#0a0f1e`/`#f7f6f1` palette; zero Alibaba branding) | **PASS (Live)** | `frontend/` (`eslint` exit 0, `tsc` exit 0, `next build` 22 routes exit 0); Playwright `02`, `06`, `07` (`375/768/1440px`, 0 overflow) |
| `REQ-04` | Product search filters + formula-safe CSV shortlist export | **PASS (Live)** | `test_catalog_search_non_ag_enforcement_and_safe_csv`, `test_csv_formula_injection_neutralization`, Playwright `02` |
| `REQ-05` | Onboarding, org membership, JWT auth, refresh rotation, logout, recovery & RBAC | **PASS (Live)** | `test_auth_refresh_rotation_logout_and_recovery`, `test_jwt_rejects_invalid_expired_tampered_and_wrong_audience`, Playwright `01` |
| `REQ-06` | Public vs private field projection & PostgreSQL RLS | **PASS (Live)** | `test_postgresql_rls_enforcement_at_db_layer`, `test_ask_api_rls_sse_dataset_vault_and_integration_isolation`, Playwright `02` & `04` |
| `REQ-07` | Full trade workflow (`RFQ -> match -> quote -> inquiry -> order -> shipment`) with non-live disclaimer | **PASS (Live)** | `test_full_trade_workflow_and_cross_tenant_isolation`, Playwright `03-trade-workflow.spec.ts` |
| `REQ-08` | Verification (`IEC_DGFT`, `GSTIN`, `APEDA_ERCMC`), private storage & short-lived download tokens | **PASS (Live)** | `test_verification_evidence_privacy_and_admin_rbac`, `test_verification_evidence_privacy_cross_tenant_download_and_upload_limits`, Playwright `04` |
| `REQ-09` | Authorized trade data adapters & zero-key AI fallback | **PASS (Live + Manual/Fallback)** | `test_trade_ai.py` (`13/13`), Playwright `05-trade-ai-outreach.spec.ts` (`docs/DATA_SOURCES.md`, `docs/AI_ADAPTERS.md`) |
| `REQ-10` | User-controlled outreach drafts with explicit manual approval gate | **PASS (Live)** | `test_outreach_requires_manual_approval_and_blocks_bulk_or_opt_out`, Playwright `05` |
| `REQ-11` | Isolated & clearly badged `is_demo` fixtures (`include_demo=false` filter) | **PASS (Live)** | `backend/app/services/seed.py`, Playwright `02-discovery-search-csv.spec.ts` |
| `REQ-12` | In-app notifications, local email inbox adapter, consent-only analytics & privacy export/deletion | **PASS (Live)** | `test_analytics_consent_and_privacy_deletion`, `test_privacy_export_and_deletion_with_lawful_retention`, Playwright `06` |
| `REQ-13` | Strict UI/UX Freeze (Section 0) across 10 frozen routes | **PASS (Live)** | `tests/e2e/verify-ui-freeze.mjs` -> `gitFreezeViolations: []`, only `Navbar.tsx` modified, `30/30` screenshots at `1440x900`/`768x1024`/`375x812` with 0 overflow |
| `REQ-14` | One stable `/ask` workspace (`Auto`, `Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`) | **PASS (Live)** | `frontend/src/app/ask/page.tsx`, Playwright `08-ask-workspace.spec.ts` (`375/768/1440px` + Hinglish prompt) |
| `REQ-15` | Local-first zero-key ASK runtime (Ollama `llama3.2:3b` + deterministic fallback + SSE `Last-Event-ID`) | **PASS (Live)** | `test_ask_engine.py`, `test_ask_api.py`, Playwright `08-ask-workspace.spec.ts` |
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
| Backend Pytest (Full Suite) | `cd backend; .\.venv\Scripts\pytest.exe -v` | `80 passed, 11 warnings in 66.94s` (`test_ask_api.py` 3 + `test_ask_engine.py` 6 + `test_ask_mcp_plugins.py` 4 + `test_ask_security.py` 27 + `test_backend_api.py` 9 + `test_security_controls.py` 11 + `test_security_integration.py` 7 + `test_trade_ai.py` 13) | `0` |
| Frontend Lint | `cd frontend; npm.cmd run lint` | `eslint` clean (0 errors, 0 warnings) | `0` |
| Frontend Typecheck | `cd frontend; .\node_modules\.bin\tsc.cmd --noEmit` | Clean (0 errors) | `0` |
| Frontend Production Build | `cd frontend; npm.cmd run build` | `next build` (Next.js 16.5.1) compiled & generated 22 routes (`/` through `/ask`) | `0` |
| UI/UX Freeze Gate | `cd tests/e2e; $env:E2E_FRONTEND_URL="http://127.0.0.1:3001"; node verify-ui-freeze.mjs` | `gitFreezeViolations: []`, `capturedCount: 30`, `overflowFailures: []`, `missingBaseline: []` | `0` |
| Playwright E2E Suite | `cd tests/e2e; $env:E2E_BACKEND_URL="http://127.0.0.1:8001"; $env:E2E_FRONTEND_URL="http://127.0.0.1:3001"; .\node_modules\.bin\playwright.cmd test` | `20 passed (49.5s)` across 9 spec files (`01`–`09`) + responsive screenshots (`375px`, `768px`, `1440px`) | `0` |
| Docker Compose Validation | `docker compose --env-file .env.example config -q` | Validated `postgres`, `backend`, `frontend`, and optional `searxng` profile | `0` |
| Secret Scan | `cd backend; .\.venv\Scripts\pytest.exe tests/test_ask_security.py -k secret` & `test_repo_and_frontend_bundle_have_no_leaked_secrets` | `0` leaked secrets in repo, `NEXT_PUBLIC_*`, or `frontend/.next` bundles | `0` |
| Post-V2.5 Backup & Restore Rehearsal | `powershell -ExecutionPolicy Bypass -File scripts/backup_restore.ps1 -Action rehearse -PgPort 5439 -PgUser agro_admin -PgPassword agroverse_admin_pass -SourceDb agroverse_db -RestoreDb agroverse_restore_verify -StorageDir "d:\AGO AI\Aggro-AI\backend\storage_data"` | `status: PASS` (`54/54` PG tables row-count matched; `92/92` files / `34,629` B SHA-256 matched; `0` mismatches; `backup_20261209T035931Z`) | `0` |

---

## 4. Deviations from Baseline & Notes

1. **Localhost Ports (`8001` / `3001` vs `8000` / `3000`):** Host ports `8000` and `3000` were already bound by an unrelated local process (`D:\AGG\`), so local verification servers ran on `127.0.0.1:8001` and `127.0.0.1:3001`. `docker-compose.yml` and `.github/workflows/ci.yml` retain standard `8000` and `3000`.
2. **Ollama Model Selection:** `qwen3:4b` timed out at `120s` / returned `tool_calls: null` on CPU (7.82 GB host RAM), whereas `llama3.2:3b` passed `/api/chat` tool-calling (`37.15s`) and structured JSON (`7.02s`). `llama3.2:3b` is set as default `OLLAMA_MODEL` with `qwen3:4b` selectable and deterministic fallback active.
3. **25 Production Readiness Checks:** See `docs/PRODUCTION_READINESS.md` — `19 PASS`, `0 FAIL`, `4 BLOCKED` (Checks `11–14` requiring external hosting/DNS/TLS/GitHub push authorization), `2 N/A` (`07` document DB, `19` native FCM push).
