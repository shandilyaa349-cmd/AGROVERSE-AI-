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

The audit did not deploy or modify production. Cloudflare/Neon/OCI secret values were not inspected.
