# AGROVERSE AI — Live Test Evidence (`T01`–`T12`)

> **Date:** 2026-12-30 UTC  
> **Branch:** `development/agroverse-core-hardening` (based on `8d5309b4eaa6d745d28c691caa9db96135f09579`)  
> **Alembic Head:** `l6f7a8b9c0d1 (head)`  
> **Policy:** Zero fabricated test results, deployments, API responses, or live email sends.

## 1. Automated Test Execution Evidence

### Backend Isolated PostgreSQL Suite (Full + Targeted Re-run)
- **Full suite command:** `backend\.venv\Scripts\python.exe scripts\test_backend_isolated.py`
- **Database:** Disposable local PostgreSQL on port `5439` (clean `alembic upgrade head` -> `l6f7a8b9c0d1`)
- **Ruff:** `All checks passed!` (`app` and `tests`)
- **Full suite result (pre-`EXPECTED_SCHEMA_REVISION` fix):** **`4 failed, 1311 passed, 13 skipped in 542.85s (0:09:02)`** (exit `1`)
  - All 4 failures stemmed from a single root cause: stale `EXPECTED_SCHEMA_REVISION = "k5e6f7a8b9c0"` in `backend/app/api/v1/health.py` (head is `l6f7a8b9c0d1`):
    1. `tests/test_admin_database_health.py:66`: `AssertionError: assert 'l6f7a8b9c0d1' == 'k5e6f7a8b9c0'`
    2. `tests/test_backend_api.py:75`: `assert 503 == 200` (`/ready`)
    3. `tests/test_pass4_system.py:62`: `503 Database readiness check failed`
    4. `tests/test_rls_core_tables_and_grants.py:293`: `assert 503 == 200` (`/ready`)
- **Post-fix targeted re-run command:** `backend\.venv\Scripts\python.exe scripts\test_backend_isolated.py tests/test_admin_database_health.py tests/test_backend_api.py tests/test_pass4_system.py tests/test_rls_core_tables_and_grants.py tests/test_hardening_p0.py tests/test_company_intelligence.py tests/test_s01_cross_tenant_isolation.py tests/test_crm_lifecycle_stage.py -v`
- **Post-fix result:** **`69 passed in 28.97s`** (exit `0`, `ruff` `All checks passed!`)
  - `tests/test_admin_database_health.py`: 3/3 passed
  - `tests/test_backend_api.py`: 9/9 passed
  - `tests/test_pass4_system.py`: 6/6 passed
  - `tests/test_rls_core_tables_and_grants.py`: 3/3 passed
  - `tests/test_hardening_p0.py`: 16/16 passed (includes `test_macro_trade_stats_do_not_set_company_trade_evidence` and `test_api_demand_refresh_filters_rfqs_and_returns_provider_statuses` with UK->EU TED provider fault isolation)
  - `tests/test_company_intelligence.py`: 19/19 passed
  - `tests/test_s01_cross_tenant_isolation.py`: 7/7 passed
  - `tests/test_crm_lifecycle_stage.py`: 6/6 passed
- **Note:** Full 1,328-test suite was **not** re-run a second time after the `EXPECTED_SCHEMA_REVISION` and `/demand/refresh` fault-isolation fixes; only the 8 targeted files (69 tests) were re-verified.

### Backend Skip Ledger (13 Skipped Tests in Full Suite)

| Test | Reason | Owner / Category | Reactivation Criteria |
|---|---|---|---|
| `tests/test_local_ollama_e2e.py:17` | Local inference is opt-in | Local AI | Enable opt-in Ollama E2E flag with running local Ollama |
| `tests/test_native_core_live.py:13` | Requires disposable local DB and GGUF | Local AI | Provide disposable DB + local GGUF model file |
| `tests/test_phase4_native_workflows.py:15` | Requires disposable PostgreSQL and local GGUF | Local AI | Provide disposable PostgreSQL + local GGUF model file |
| `tests/test_phase4_pgvector_local.py:18` | Disposable pgvector URL not provided | DB / Vector | Set disposable pgvector PostgreSQL URL |
| `tests/test_phase5_rag_pgvector.py:120` | Disposable Phase 5 cluster not requested | DB / Vector | Provision Phase 5 pgvector cluster & enable flag |
| `tests/test_phase5_rag_pgvector.py:138` | Disposable Phase 5 cluster not requested | DB / Vector | Provision Phase 5 pgvector cluster & enable flag |
| `tests/test_phase5_rag_pgvector.py:158` | Explicit local model test only | Local AI | Enable explicit local model test flag |
| `tests/test_phase5_rag_pgvector.py:178` | Disposable Phase 5 cluster not requested | DB / Vector | Provision Phase 5 pgvector cluster & enable flag |
| `tests/test_phase5_rag_pgvector.py:193` | Disposable Phase 5 cluster not requested | DB / Vector | Provision Phase 5 pgvector cluster & enable flag |
| `tests/test_phase5_rag_pgvector.py:208` | Disposable Phase 5 cluster not requested | DB / Vector | Provision Phase 5 pgvector cluster & enable flag |
| `tests/test_staging_schema_contract.py:75` (x2) | `AGROVERSE_ISOLATED_STAGING_DATABASE_URL` / `AGROVERSE_ISOLATED_TENANT_A` not configured | Staging Infra | Configure read-only isolated staging Neon DB URL and tenant A |
| `tests/test_tinyfish_research.py:178` | Billable TinyResearch staging test disabled | External Paid API | Set `TINYFISH_STAGING_INTEGRATION=1`, `ASK_OPTIONAL_INTEGRATIONS_ENABLED=true`, and `TINYFISH_API_KEY` |

### Full Backend Mypy Baseline Check (`scripts/check_backend_types.py`)
- **Result:** **`mypy found 204 errors, 22 beyond the baseline`** (exit `1`; baseline in `backend/mypy-baseline.json`: 187 errors across 114 keys).
- **Ratchet status:** `backend/mypy-baseline.json` was **NOT** modified (ratchet downward only when total decreases with 0 new errors).
- **Touched hardening files:** 0 errors in `company_intel.py`, `outreach.py`, `company_intelligence.py`, `agents.py`, `entity_matching.py`, `registry.py`, `research_queue.py`, `verification.py`, `store.py`, and `health.py`.
- **22 new errors beyond baseline (all in prior dirty/untracked files outside this round):**
  - `app/api/ask.py`: 1 (`union-attr`)
  - `app/services/ai_providers.py`: 1 (`assignment`)
  - `app/services/ask_quality.py`: 3 (`var-annotated`)
  - `app/services/company_intel/adapters.py`: 1 (`misc`)
  - `app/services/company_intel/overture_provider.py`: 2 (`union-attr`)
  - `app/services/company_intel/procurement_providers.py`: 1 (`var-annotated`)
  - `app/trade_ai/agent_handlers.py`: 9 (`union-attr` x8, `operator` x1)
  - `app/trade_ai/ask/native_math.py`: 2 (`arg-type`, `assignment`)
  - `app/trade_ai/ask/orchestrator.py`: 1 (`var-annotated`)
  - `app/trade_ai/ask/sourcing_sources.py`: 1 (`var-annotated`)

### Mobile Checks (`mobile/`)
- `npm.cmd run typecheck` (`tsc --noEmit`): **PASS** (`TYPECHECK_EXIT=0`)
- `npm.cmd run lint` (`eslint .`): **PASS** (`LINT_EXIT=0`, 0 errors, 9 `@typescript-eslint/array-type` warnings in `companyIntelligence.ts` (7) and `Workspace.tsx` (2))
- `npm.cmd test`: **PASS** (`TEST_EXIT=0`, `18 pass, 0 fail, 0 cancelled, 0 skipped`, `duration_ms 5991.128`)

## 2. Live Bounded Keyless Public API Smoke Tests (`T03`)

- **Timestamp (UTC):** `2026-12-30T15:58:20.466561+00:00`
- **Mode:** Bounded read-only queries (`limit=2`), keyless, fair-access compliant

| Provider | Status | HTTP Status | Returned | Latency (ms) | Notes |
|---|---|---|---|---|---|
| `gleif` | `verified` | `200` | `2` candidates | `1221.1` | Found 2 GLEIF record(s). |
| `sec_edgar` | `verified` | `200` | `2` candidates | `858.0` | Found 2 SEC EDGAR filer(s). |
| `wikidata` | `unverified` | `200` | `2` candidates | `2743.4` | Found 2 Wikidata entity match(es). |
| `world_bank` | `verified` | `200` | `2` rows | `334.2` | `IND` / `TM.VAL.FOOD.ZS.UN` macro indicator. |
| `uk_contracts_finder` | `ok` | `200` | `2` notices | `2047.9` | Keyword `fruit`, OCDS API. |
| `eu_ted_v3` | `ok` | `200` | `2` notices | `1676.4` | EU TED Search API v3. |

## 3. Verification Scenario Matrix (`T01`–`T12`)

| ID | Scenario | Status | Evidence / Blocker |
|---|---|---|---|
| **T01** | Auth + tenant isolation (`SEC-01`) | **PASS (LOCAL PG)** | `test_sec01_provider_runs_and_demand_signals_tenant_isolation` + `test_s01_cross_tenant_isolation.py` (7/7) passed on clean PostgreSQL with RLS. |
| **T02** | Farmer onboarding + product | **NOT RE-RUN** | Existing backend/frontend routes preserved; not re-exercised end-to-end in this session. |
| **T03** | Buyer search + source outage | **PASS (LIVE + UNIT)** | All 6 keyless APIs returned HTTP 200 (table above); unknown provider handling verified (`test_unknown_provider_id_reported_explicitly`). |
| **T04** | Evidence quality (`DATA-01`) | **PASS (LOCAL PG)** | Query hint non-mutation, null-country non-merge, and `deliverability_confirmed=False` verified. |
| **T05** | Demand matching (`DEM-01`) | **PASS (LOCAL PG)** | Active public & private signals matched; expired, quarantined, and cross-tenant private signals rejected. |
| **T06** | Worker restart + cancel (`JOB-01/02`) | **PASS (LOCAL PG)** | Idempotency, cancel, retry, lease recovery, cross-tenant isolation, and shared pipeline verified. |
| **T07** | CRM + email (`CRM-01`) | **PARTIAL (DRY-RUN)** | Idempotent DB unique constraint + code path implemented. Zero live emails sent. |
| **T08** | RFQ + order | **NOT RE-RUN** | Existing trade ops preserved; not re-exercised end-to-end in this session. |
| **T09** | Staging deploy + backup (`REL-01`) | **BLOCKED (EXTERNAL)** | Explicit `NO_DEPLOY` CI gate + `DEPLOYMENT_RUNBOOK.md` added. No remote HTTPS host or `docker`/`psql` on PATH. |
| **T10** | Android install (`MOB-01`) | **BLOCKED (EXTERNAL)** | Mobile `typecheck`/`lint`/`test` (18/18) passed and wired into PR CI; `android-eas.yml` hardened. Signed APK/device install blocked on `EXPO_TOKEN`, `eas`, and Android device. |
| **T11** | Resilience + performance | **PARTIAL** | Bounded parallelism (`max_workers=4`) & keyless API latencies recorded; no load benchmark / p95 SLA claim made. |
| **T12** | AI grounded QA | **PARTIAL** | Shared Ollama helper returns honest `unavailable` fallback when unreachable; live Ollama model evaluation not run. |
