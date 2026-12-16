# Deployment guide and release gate

## Local verification topology

- PostgreSQL: `127.0.0.1:5439`
- FastAPI: `127.0.0.1:8001`
- Next.js: `127.0.0.1:3001`
- ASK worker: `backend/.venv/Scripts/python.exe -m app.ask_worker`

## Required release sequence

1. Commit the intended application, migrations, tests, and docs together; exclude `.env*`, tokens, generated worker bundles, and local artifacts.
2. From a clean checkout, install backend/frontend dependencies and run Alembic upgrade.
3. Verify Neon has the required migration head and runtime/admin roles with read-only checks.
4. Configure `APP_ENV=production`, explicit HTTPS CORS/frontend origins, separate runtime/admin database bindings, durable storage, Resend sender/webhook settings, Turnstile, and dedicated vault/JWT secrets.
5. Provide a production `NEXT_PUBLIC_API_URL`; the frontend now fails the production build rather than silently calling localhost.
6. Provide a real scheduler/worker consumer for `dispatch_mode=worker_cron` ASK jobs and monitors.
7. Run CI and the full E2E suite from the clean checkout.
8. Deploy only to authorized staging, smoke-test without real outreach, and review logs before any production decision.

## Isolated Cloudflare staging (required before release)

Use `backend/wrangler.staging.jsonc`; it deliberately names a separate Worker,
frontend origin, R2 bucket, Workers AI binding, two Hyperdrive bindings, and a
five-minute Cron trigger. The two Hyperdrive IDs are zero placeholders and must
be replaced with resources connected to an isolated Neon branch. The staging
Worker must not reuse the production Hyperdrive ID.

Create the following resources in the staging Cloudflare account before running
Wrangler:

- Worker: `agroverse-api-staging`
- R2 bucket: `agroverse-private-staging`
- Hyperdrive: `agroverse-staging-runtime` and `agroverse-staging-admin`, each
  connected to the isolated Neon staging branch with least-privilege roles.
- Workers AI binding: `AI`
- Frontend origin: `https://frontend-staging.shandilyaa349.workers.dev`

Add these Worker secrets through Wrangler's interactive prompt or the
Cloudflare dashboard; never put values in Git or chat:
`JWT_SECRET_KEY`, `VAULT_MASTER_KEY`, `TURNSTILE_SITE_KEY`,
`TURNSTILE_SECRET_KEY`, `RESEND_API_KEY`, `EMAIL_WEBHOOK_SECRET`,
`EMAIL_UNSUBSCRIBE_URL`, `OPENAI_COMPAT_API_KEY`, and the private storage
credentials required by the selected R2/S3 adapter. Set
`AI_ALLOW_DETERMINISTIC_FALLBACK=false`, `TURNSTILE_ENFORCE=true`,
`MONITOR_SCHEDULER_ENABLED=false`, and `APP_ENV=staging`.

The Worker now refuses to serve requests when `APP_ENV`, either Hyperdrive
binding, Turnstile, email, vault, or live AI configuration is missing. Cron
invokes the durable PostgreSQL-backed ASK lease queue; expired leases are
recoverable, attempts are bounded, and idempotency remains database-enforced.

Before deploying the staging Worker, run the opt-in read-only Neon checks with
URLs for the isolated branch only:

```powershell
$env:AGROVERSE_ISOLATED_STAGING_DATABASE_URL = "<isolated-runtime-url>"
$env:AGROVERSE_ISOLATED_STAGING_ADMIN_DATABASE_URL = "<isolated-admin-url>"
$env:AGROVERSE_ISOLATED_TENANT_A = "<tenant-a-uuid>"
$env:AGROVERSE_ISOLATED_TENANT_B = "<tenant-b-uuid>"
$env:AGROVERSE_ISOLATED_ASK_DOCUMENT_A = "<tenant-a-private-synthetic-document-uuid>"
$env:AGROVERSE_ISOLATED_ASK_DOCUMENT_B = "<tenant-b-private-synthetic-document-uuid>"
backend\.venv\Scripts\pytest.exe -q -m integration backend/tests/test_staging_schema_contract.py
```

Verify independently that the connection URLs target the approved isolated staging
database and use separate login roles. Seed one private synthetic ASK document per
tenant before running the read-only check; use its row UUID above. The test
requires each tenant to read its own document and only its own document among
the two fixtures. Public catalog rows are not suitable isolation fixtures.

The checks require TLS, the Alembic head expected by the current checkout, a non-superuser
runtime role without `BYPASSRLS`, table grants, RLS-enabled tables, and
cross-tenant read isolation. They skip when the isolated variables are absent;
that skip is a release blocker, not a pass.

The audit did not deploy or modify production. Cloudflare/Neon/OCI secret values were not inspected.
