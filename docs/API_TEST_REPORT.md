# AGROVERSE AI — API & Verification Test Report (Pass 4)

**Date:** 2026-12-14  
**Target Environment:** Local PostgreSQL 16 (`127.0.0.1:5439`, schema head `b2c3d4e5f6a8`) + temporary local FastAPI (`127.0.0.1:8001`) + temporary local Next.js (`127.0.0.1:3001`), cleanly shut down after QA (`PORTS_CLEAN`).

---

## 1. Test Suite Totals

| Check | Command | Exact Result |
|---|---|---|
| **Alembic Migrations** | `.\.venv\Scripts\alembic.exe upgrade head` | Exit `0` — head `b2c3d4e5f6a8` |
| **Backend Lint** | `.\.venv\Scripts\python.exe -m ruff check app tests` | Exit `0` — `All checks passed!` |
| **Full Backend Suite** | `.\.venv\Scripts\python.exe -m pytest -q` | Exit `0` — **`285 passed, 3 skipped, 10 warnings in 208.50s`** |
| **Frontend Lint** | `.\node_modules\.bin\eslint.cmd .` | Exit `0` — `0` errors/warnings |
| **Frontend Auth Unit** | `node --experimental-strip-types --test src/lib/auth-session.test.ts` | Exit `0` — **`2 passed, 0 failed`** |
| **Frontend Production Build** | `.\node_modules\.bin\next.cmd build` | Exit `0` — `115.33s`, TypeScript `20.9s`, `24` routes |
| **Playwright Regression Spec** | `tests/e2e/specs/08-marketplace-regressions.spec.ts` | Exit `0` — **`11 passed (55.4s)`** |

### Skipped Tests (Explicitly Documented)
1. `backend/tests/test_staging_schema_contract.py` (**2 skipped**): `AGROVERSE_ISOLATED_STAGING_*` environment variables are unset locally (isolated Neon staging branch not connected).
2. `backend/tests/test_tinyfish_research.py` (**1 skipped**): Opt-in live `TINYFISH_API_KEY` is unset (no live TinyFish credit spent).
3. `tests/e2e/specs/01..07`: Require `E2E_DEMO_PASSWORD` in the runner environment (unset during verifier QA; `08-marketplace-regressions.spec.ts` and live multi-viewport script `qa_13_e2e_dark.mjs` executed instead).

---

## 2. Backend Suite Breakdown by Module (`pytest`)

- **Unit & Guard Modules:** `test_state_machine` (`6`), `test_ask_deep_research_profile` (`9`), `test_ask_embeddings` (`3`), `test_ask_engine` (`24`), `test_trade_ai` (`14`), `test_outreach_data_model` (`4`), `test_tinyfish_adapter` (`3`), `test_production_configuration` (`6`), `test_turnstile_production` (`2`), `test_database_tls` (`2`), `test_demo_production` (`2`).
- **Integration, API & Commerce:** `test_backend_api` (`9`), `test_marketplace_upgrades` (`10`), `test_pass4_system` (`6`), `test_atomic_trade_writes` (`2`), `test_admin_database_health` (`1`), `test_storage_backends` (`6`), `test_worker_database_bindings` (`7`), `test_cloudflare_staging_config` (`1`).
- **Outreach & Email:** `test_outreach_crm_slice` (`3`), `test_outreach_research` (`8`), `test_outreach_email` (`9`), `test_outreach_tenant_validation` (`2`), `test_outreach_section_c` (`3`), `test_email_delivery` (`9`), `test_gmail_oauth` (`4`).
- **ASK, RAG, Memory & MCP:** `test_ask_api` (`8`), `test_ask_documents` (`7`), `test_ask_dispatch_and_edge_limits` (`4`), `test_agent_memory` (`1`), `test_scheduler_tick` (`1`), `test_integration_mcp_routes` (`40`), `test_ask_mcp_plugins` (`4`), `test_sellbird_mcp` (`10`).
- **Security:** `test_ask_security` (`32`), `test_security_controls` (`12`), `test_security_integration` (`7`), `test_streaming_limits` (`2`).

---

## 3. Live API Probes & Measured Latencies (`127.0.0.1:8001`, 20 requests/endpoint)

| Endpoint | HTTP Status / Outcome | p50 Latency | p95 Latency |
|---|---|---:|---:|
| `GET /health` | `200 OK` | `3.81 ms` | `4.44 ms` |
| `GET /ready` | `200 OK` (`ready`) | `10.74 ms` | `15.09 ms` |
| `GET /api/v1/diagnostics` | `200 OK` (`ok`) | `65.80 ms` | `165.38 ms` |
| `GET /api/v1/companies` | `200 OK` | `41.73 ms` | `150.00 ms` |
| `GET /api/v1/products` | `200 OK` | `41.88 ms` | `81.25 ms` |
| `GET /api/v1/rfqs/public` | `200 OK` | `42.61 ms` | `69.73 ms` |
| `GET /api/v1/trade-ai/observations` | `200 OK` | `22.29 ms` | `37.42 ms` |
| `GET /api/v1/companies/me` | `200 OK` (auth) | `39.88 ms` | `74.28 ms` |
| `GET /api/v1/quotes` | `200 OK` (auth) | `36.46 ms` | `51.63 ms` |
| `GET /api/ask/providers/status` | `200 OK` | `197.13 ms` | `348.90 ms` |

### Additional Live Functional API Checks
- **Verification Connectors:** `GET /api/v1/verifications/connectors/status` returned DGFT IEC, GSTIN, and APEDA e-RCMC statuses (`unavailable` when credentials unset); `POST /api/v1/verifications/{id}/check` returned `connector_status: "unavailable"` with official portal URL and timestamp.
- **Auth & RBAC:** Unauthenticated `GET` to `/companies/me`, `/verifications`, `/leads`, `/orders`, `/api/ask/documents` returned `401`; supplier token on `/admin/moderation/queue` returned `403`; cross-tenant evidence lookup returned `404` (RLS); cross-tenant `agent-memory` delete returned `403`/`404`.
- **Database Integrity:** `PG_TABLES=68`, `RLS_TABLES=56`, `PG_POLICIES=61`, `ck_order_no_live_payment` verified present.

---

## 4. Live Browser & Multi-Viewport Verification

- **`qa_13_e2e_dark.mjs` (`QA13_E2E_MULTI_VIEWPORT_PASSED`):**
  - Routes tested across `1440x900`, `768x1024`, and `390x844`: `/`, `/verification`, `/ask`, `/trade-intelligence`, `/products`, `/suppliers`, `/buyers`, `/rfqs`, `/categories`, `/shortlist`, `/dashboard`, `/inquiries`, `/orders`, `/outreach`, `/privacy`, `/notifications`.
  - Observed `consoleErrors: 0`, `pageErrors: 0`, `serverErrors: 0`, horizontal overflow `0` (`scrollWidth <= clientWidth + 2`).
  - Confirmed dark `#0a0f1e` surface on marketplace routes and `data-surface="ask-light"` preserved on `/ask`.

### 2026-12-15 QA checkpoint

The real local API and database regression checks two successful explicit fixture submissions, persisted values after browser reload, isolation for a private request, denial when signed out, and a supplier quote on the intentionally shared request. No endpoint semantics changed for existing API clients.

---

### 2026-12-14 verification

Local PostgreSQL + FastAPI retest: 252 passed, 3 skipped. The new PDF regression extracts date-stamped source labels, URI targets, wrapped links and explicit unknowns; the second organization receives 404. An external email provider was not contacted.

---

### 2026-12-13 scope update

[Exact staging push CI](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48980627743): 251 backend passed, 3 skipped (two hosted database checks and one live TinyFish check). Local Chromium intercepted all API calls for the new form test: ASK emitted no write; explicit form submission produced one draft POST and no approval/send call. This is browser request evidence, not a fresh live API or delivery retest.

---

The complete backend suite passed **164 tests**, with **2 skipped** tests. Ruff passed across `app` and `tests`.

Covered areas include health/readiness, auth and token rotation, catalog and agriculture-only validation, RFQ/quote/order workflows, tenant isolation, verification/storage limits, privacy, ASK jobs and SSE, trade intelligence, outreach approval, state transitions, rate limiting, production validation, and database transport policy.

The local API was started on `127.0.0.1:8001` after Alembic reported the local database at head. `/health`, `/ready`, `/api/v1/health`, and `/api/v1/ready` returned 200. No production API was contacted.

Warnings remain from Pydantic `schema_json` field shadowing and pytest/Starlette deprecations; they did not fail the suite.
