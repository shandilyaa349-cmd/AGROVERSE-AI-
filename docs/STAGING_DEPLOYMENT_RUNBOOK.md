# Cloudflare and Neon staging runbook

## Decision and scope

**NO-GO for deployment** until the infrastructure, secret configuration, isolated database checks and explicit authorization below are complete. Local dry runs do not establish that Python Workers can run the API or reach Neon. No cloud resources were created or changed by this preparation.

## Architecture

```mermaid
flowchart LR
  U[Browser / installed PWA] --> F[Vinext frontend staging Worker]
  F -->|public assets| A[Worker assets]
  U -->|HTTPS, explicit CORS| B[FastAPI Python staging Worker]
  B --> H[Runtime Hyperdrive]
  B --> J[Internal admin Hyperdrive]
  H --> N[(Isolated Neon staging branch)]
  J --> N
  B --> R[Private staging R2 binding]
  C[Cloudflare Cron every 5 minutes] --> B
  M[Authorized migration runner] -->|direct TLS migration role| N
  B --> T[Turnstile verification]
```

The frontend is built with Vinext and the Cloudflare Vite plugin. The normal Next.js build remains a separate local or Node deployment path. The staging Wrangler frontend configuration uses the generated `.cloudflare/output/v1/workers/default` bundle and assets. The API uses `backend/worker.py` and `backend/wrangler.staging.jsonc`. The browser calls the API directly, so the public API URL must be set at build time and CORS must match the actual frontend origin. The API uses native R2 bindings and two distinct Hyperdrive connections. The scheduled handler processes bounded durable PostgreSQL jobs. Its leases and retry limits require runtime verification. Turnstile remains live and fail-closed in staging.

Cloudflare documents [pg8000 with Hyperdrive](https://developers.cloudflare.com/hyperdrive/examples/python-workers/) and [Python Worker runtime limitations](https://developers.cloudflare.com/workers/languages/python/stdlib/). In particular, threading is not functional in the Python runtime, while FastAPI normally uses a thread pool for synchronous routes and dependencies. This application contains such routes and dependencies. Verify authentication and database-backed requests in the actual Worker runtime before a GO decision. A bundle dry run cannot establish compatibility. If these requests fail, use an authorized container-hosted FastAPI staging path or undertake a separately tested async adaptation before release.

## Environment boundaries

Local development uses loopback PostgreSQL and the Next.js development server. The staging templates explicitly select `APP_ENV=staging`, no demo seed, private R2, strict Turnstile, no outbound email, no paid AI or optional integrations, and deterministic AI. This mode does not provide email delivery, cloud synthesis or live provider verification. It is rejected in production. Production configuration and deployment are outside this runbook.

| Setting | Location | Purpose |
|---|---|---|
| `FRONTEND_URL`, `CORS_ORIGINS` | API staging vars | Replace the `.invalid` origin with the exact HTTPS staging frontend origin. No wildcard. |
| `NEXT_PUBLIC_API_URL` | frontend build environment | HTTPS staging API base ending in `/api/v1`. Rebuild when it changes. |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | frontend build environment | Public site key matching the staging hostname. It is embedded in the client. |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | API staging bindings | Match the frontend key and verify challenges server-side. Keep the secret server-side. |
| `JWT_SECRET_KEY`, `VAULT_MASTER_KEY` | API secret bindings | Independent strong random secrets. Configure through an authorized secret store. Never commit values. |
| `HYPERDRIVE`, `HYPERDRIVE_ADMIN` | API bindings | Distinct staging Hyperdrive IDs connected to separate database roles on the same isolated branch. Replace both placeholder IDs. |
| `PRIVATE_STORAGE` | API R2 binding | Private staging bucket. Keep public access disabled. |
| `STAGING_OFFLINE_PROVIDERS`, `EMAIL_BACKEND`, `AI_PROVIDER` | API staging vars | Explicitly disable outbound email and paid providers; deterministic results are labeled. |
| `MONITOR_SCHEDULER_ENABLED`, `SCHEDULER_MAX_JOBS_PER_TICK` | API staging vars | Bound scheduled work and monitor execution. |

The Worker validates required bindings at runtime. `python scripts/check_staging_config.py --release` rejects placeholder origins, IDs and missing public build settings. This offline check cannot prove resource ownership, isolation, secret correctness or connectivity. Set actual values only after infrastructure is authorized. Use no credentials in source, build logs or reports. If live providers are later requested, review their costs, security and delivery separately before changing the offline controls.

## Infrastructure and database preparation

1. Obtain explicit authorization to provision an isolated Neon staging branch. Confirm its parent, expiry, backups and that no production data is copied. Create separate runtime and migration/internal roles. The runtime role must be `NOSUPERUSER NOBYPASSRLS`, must not own application tables, and must have only required grants. The migration role owns schema changes. Review the internal admin role separately because internal sessions can set the application bypass context.
2. Require TLS with certificate and hostname verification for direct connections. Enable `vector` on the isolated branch with an authorized role. Use the direct migration connection for Alembic, not the pooled runtime URL. Confirm the current Alembic head with `alembic heads`.
3. Grant runtime schema usage, required table DML, sequences and vector usage. Existing migrations recognize `agroverse` and `agroverse_runtime`; if another role name is used, apply reviewed equivalent grants explicitly. Set default privileges for the actual migration owner. Verify RLS policies and that the runtime cannot alter tables or bypass RLS.
4. Obtain authorization for private R2, two distinct Hyperdrive configurations, staging Workers and staging Turnstile settings. Confirm each Hyperdrive points to the isolated branch and the correct role. No production binding may be reused. Replace template IDs and origins in the staging configuration only.
5. Run `alembic upgrade head` on the isolated branch only after approval. Check the version, grants and policies. Seed only synthetic acceptance fixtures through a reviewed staging procedure. Run the opt-in `tests/test_staging_schema_contract.py` with isolated runtime/admin URLs and two synthetic tenant IDs supplied securely. Its skips are blockers. Verify denied cross-tenant reads and writes separately through API tests.

## Local checks and approval

Run the normal backend and frontend checks in a clean checkout, including Ruff, mypy, pytest, lint, TypeScript, auth tests, Next.js build and Playwright. Run the Vinext build with the intended public staging URL and public Turnstile key. Use the pinned Wrangler version from CI and `WRANGLER_JS` pointing to its JavaScript entrypoint. Both `scripts/check_frontend_dry_run.py` and `scripts/check_worker_dry_run.py` use `deploy --dry-run` only. No Cloudflare token is needed. CI uses reserved placeholder URLs for packaging and cannot certify live configuration.

Use `scripts/check_worker_dry_run.py --fresh-vendor` with `uv` installed to vendor the pinned Pyodide platform wheels in a temporary directory. The hashes and versions are recorded in `backend/pylock.staging.toml`. This follows the Cloudflare Pywrangler target and package index without requiring a working host Pyodide virtual environment. After reviewing changes to dependencies or the Worker compatibility date, update the platform and SDK pins as needed, then run `python scripts/vendor_staging_worker.py --refresh-lock` and review the lock diff. The backend type check compares the full mypy result against `backend/mypy-baseline.json` and fails on new errors. The baseline contains existing errors and requires review before changes. It is not a clean type-check pass.

For an independently reviewed staging artifact, run `python scripts/prepare_staging_worker.py --output <new-directory>`. This copies the application and staging configuration and vendors the locked dependencies without deploying. Run Wrangler dry-run from that directory before any separately authorized release.

The manual staging readiness job runs only on `workflow_dispatch` from `staging` and references the GitHub `staging` environment. Configure required reviewers and branch restrictions in GitHub before relying on this gate. The job records approval without deploying. A separate authorized operator must review release inputs, dry-run output, isolation evidence and backup readiness before any actual deployment. No production deployment job is provided.

## Authorized deployment sequence

After approval, verify the target account and isolated branch independently, configure staging secrets in Cloudflare, run migrations and verify the database, then build the frontend with real staging public settings. Run `--release` preflight and both dry runs again. Only an authorized operator may deploy the API and frontend using their respective `wrangler.staging.jsonc` files. Confirm `/health`, `/ready`, CORS, authentication, private file access and Cron execution. Inspect redacted logs and request IDs. A dry run alone does not test Python package imports, network sockets, R2 await behavior, Hyperdrive TLS, or scheduler execution in the actual Worker runtime.

## Recovery and rollback

Record the previous Worker versions and current database revision before release. Confirm Neon restore-point availability and retention, and obtain approval for a recovery branch before any restore. Roll back a Worker to its known-good staging version only after checking schema compatibility. Prefer forward fixes for migrations. Test a supported downgrade on a disposable database first. Some migrations drop data or cannot be reversed safely, so do not blindly downgrade a shared branch. If schema recovery is needed, stop staging writers and Cron, restore into an isolated recovery branch, validate data and grants, then obtain approval to repoint staging bindings. Recheck readiness and tenant isolation before reopening.

## Acceptance checklist

Use synthetic Indian basmati rice and UAE trade-lane records only. Record timestamps, Worker versions, database revision and redacted evidence for each item.

- Register and log in with Turnstile, then verify logout and expired-session handling. Email delivery remains disabled.
- Search marketplace listings and inspect buyer and supplier discovery, including demo and evidence labels.
- Run ASK with local deterministic provider settings, inspect real job progress, citations and report limitations, then verify retry and interrupted lease recovery.
- Save and compare a supplier, create an RFQ, submit a quotation from the supplier organization, accept it as the buyer and record manual order milestones.
- Verify another organization cannot read or modify private RFQs, orders, messages, documents or reports. Verify private R2 objects are inaccessible without authorization.
- Test mobile PWA navigation, install where supported, offline fallback and reconnection. Confirm private responses are not cached.
- Verify error and readiness behavior with unavailable dependencies. Review redacted request IDs, job failures and alerts. Do not send email or use paid integrations.
