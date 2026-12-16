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
