# AGROVERSE AI release blocker fixes — 2026-12-12

Baseline: `staging` at `b291666`.

This pass implemented repository-fixable release controls. It did not deploy a
Worker, write to Neon, send email, activate Sellbird, enable autopilot, or use
production data.

## 1. Cloudflare infrastructure

### Implemented

- Added `backend/wrangler.staging.jsonc` for an isolated Worker, frontend
  origin, separate runtime/admin Hyperdrive bindings, private R2 bucket,
  Workers AI binding, and a five-minute Cron trigger.
- Added `validate_worker_bindings()` so a Worker refuses to serve when `APP_ENV`,
  secure secrets, live AI, Turnstile, private storage, or either Hyperdrive
  binding is missing.
- Added the Worker `scheduled()` entrypoint and shared `scheduler_tick` service.
  The existing PostgreSQL queue provides leases, retry backoff, idempotency,
  and interrupted-job recovery.
- Updated `deploy_worker.ps1` to select staging explicitly and refuse placeholder
  Hyperdrive IDs before packaging.
- Added staging/production-equivalent Turnstile and shared rate-limit behavior.

### Evidence

- `test_cloudflare_staging_config.py`: passed.
- `test_worker_database_bindings.py`: passed, including missing-config and
  missing-admin-binding fail-closed cases.
- `test_scheduler_tick.py`: passed, proving bounded processing and maintenance.
- Wrangler dry-run reproduced the previous packaging risk: local `.venv`
  content was attached and the report showed approximately 338 MB / 24,797
  modules. It was interrupted before upload. The isolated staging deploy script
  now refuses placeholder resources before reaching that step.

### Remaining external setup

Replace the two zero Hyperdrive IDs with resources connected to an isolated Neon
branch, create the staging R2 bucket, configure the Workers AI binding, add
secrets through Wrangler/dashboard, and run the staging-only dry run.

## 2. Neon database

### Implemented

- Added opt-in read-only schema/privilege/TLS/RLS tests in
  `backend/tests/test_staging_schema_contract.py`.
- The checks require explicit isolated-staging URLs and two distinct tenant
  UUIDs; they reject loopback URLs and never use `DATABASE_URL`.
- Checks cover Alembic head `ab12cd34ef56`, TLS, runtime role restrictions,
  table grants, RLS-enabled tables, and cross-tenant reads.

### Evidence

- Local PostgreSQL read-only query reported Alembic head `ab12cd34ef56`.
- Full suite passed; isolated Neon tests skipped because no authorized isolated
  Neon branch URLs/tenant IDs are present in this workspace.

### Remaining external setup

Create the isolated Neon branch, provision separate runtime/admin roles, apply
and roll back migrations only there, set the four `AGROVERSE_ISOLATED_*`
variables, and run the integration tests. Production Neon was not touched.

## 3. AI provider layer

### Implemented

- Added `AI_ALLOW_DETERMINISTIC_FALLBACK` configuration.
- Development/test may retain the deterministic taxonomy helper; staging and
  production must disable it and select a live provider.
- Provider outages now raise `AIProviderUnavailableError`; the API maps it to a
  sanitized 503 response instead of silently returning a mock/deterministic
  answer.
- Provider status reports `unavailable:<provider>` and requires a live provider
  in secure environments.
- ASK provider status now exposes the same resolved provider state instead of
  always reporting a connected deterministic provider.

### Evidence

- Secure provider failure regression test passed.
- Full backend suite: 172 passed, 4 skipped.
- Local Ollama probe remains blocked with the exact observed condition: the
  endpoint at `127.0.0.1:11434` refused the connection.

### Remaining external setup

Provide an authorized reachable Ollama endpoint or a verified Groq-compatible
credential/model in staging. No AI response was fabricated.

## 4. Research and MCP

Repository guards and existing provenance handling remain intact. No live MCP
server or TinyFish research run was available in this workspace, so no live
research/contact result is reported. TinyFish remains disabled and no run was
created. This is an external integration blocker.

## 5. Sellbird and email

Human approval and suppression controls remain enforced; no campaign or email
was activated. Resend was inspected read-only and had no configured sender
domain/webhook. A live Gmail application adapter/workspace contract was not
available in the repository or connected staging environment. These remain
external/configuration blockers.

## 6. RAG and memory

Tenant-scoped document extraction, chunk persistence, lexical retrieval, and
page/location citations are covered by the existing tests. No live vector store,
embedding provider, or isolated staging persistence was available, so semantic
retrieval and restart persistence remain unverified rather than marked passed.

## 7. Full application QA

- Local FastAPI was started against PostgreSQL 16 on port 5439.
- `/health`, `/ready`, `/api/v1/health`, `/api/v1/categories`, and
  `/api/v1/products?limit=1` returned 200.
- Ruff passed for the full backend source/tests.
- Full backend suite: **172 passed, 4 skipped**.
- One pagination-sensitive test was hardened to request a bounded page large
  enough for its own synthetic fixture; the focused test then passed.

The authenticated staging workflows remain unverified until isolated staging
credentials and the required external bindings exist.

## 8. Release supervision

### Changed files

- `backend/app/core/config.py`
- `backend/app/core/worker_bindings.py`
- `backend/app/security/config.py`
- `backend/app/security/middleware.py`
- `backend/app/trade_ai/ai_adapter.py`
- `backend/app/services/scheduler_tick.py`
- `backend/app/api/ask.py`
- `backend/app/main.py`
- `frontend/src/lib/ask-types.ts`
- `backend/worker.py`
- `backend/deploy_worker.ps1`
- `backend/wrangler.jsonc`
- `backend/wrangler.staging.jsonc`
- `.env.example`
- focused regression/integration tests and deployment documentation

### Go/no-go

**NO-GO for production.** Repository-fixable controls are implemented and
verified. Release remains blocked by isolated Neon branch/RLS/privilege proof,
real Cloudflare staging bindings/secrets and a clean Worker package, live AI
provider access, and the unverified MCP/TinyFish/Sellbird/Gmail/vector-memory
integrations. No production deployment should occur until those external gates
produce evidence.
