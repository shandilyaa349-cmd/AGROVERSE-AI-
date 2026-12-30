# AGROVERSE AI — Deployment & Operations Runbook

> **Status:** Explicit **NO-DEPLOY** gate enforced in CI. No remote staging or production host has been deployed by automated workflows.
> **Primary Free-First Staging Path:** Docker Compose on an authorized HTTPS host with PostgreSQL (or Cloudflare Workers dry-run validated in CI; note durable Python background workers require a persistent process host).

## 1. Prerequisites (Operator-Provided)

- Authorized Linux host (e.g., Oracle Free Tier ARM/AMD, Hetzner, or internal VM) with Docker + Compose v2 and HTTPS reverse proxy (Caddy/Nginx/Cloudflare Tunnel).
- Managed or containerized PostgreSQL 16+ with separate **admin** (migrations) and **runtime** (non-owner, RLS-enforced) roles.
- Environment file (never committed): copy `.env.example` -> `.env` and populate strong secrets (`SECRET_KEY`, `DATABASE_URL`, `ADMIN_DATABASE_URL`, `CORS_ORIGINS`).
- Optional: local Ollama container/service if grounded AI summarization is desired (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`). When absent, the platform returns deterministic evidence honestly.

## 2. Pre-Deploy Backup & Migration Gate

Always take a logical backup **before** applying migrations to an existing database:

```bash
# 1. Backup existing database
pg_dump --format=custom --no-owner "$ADMIN_DATABASE_URL" -f "backups/agroverse_$(date -u +%Y%m%dT%H%M%SZ).dump"

# 2. Verify single Alembic head, health constant sync, and run migrations
cd backend
alembic heads
# Expected single head: l6f7a8b9c0d1 (head)
# Verify app/api/v1/health.py EXPECTED_SCHEMA_REVISION == "l6f7a8b9c0d1" (updated from stale k5e6f7a8b9c0)
alembic upgrade head
```

### Migration Rollback (if required)

```bash
# Roll back only the latest migration if needed
alembic downgrade k5e6f7a8b9c0

# Full restore from pre-deploy backup
pg_restore --clean --if-exists --no-owner -d "$ADMIN_DATABASE_URL" backups/<timestamp>.dump
```

## 3. Staging Deployment Procedure (Docker Compose + HTTPS)

```bash
# 1. Checkout exact approved commit SHA
git fetch origin
git checkout <APPROVED_COMMIT_SHA>

# 2. Validate compose configuration
docker compose config -q

# 3. Build & start services (API + durable worker + frontend + db)
docker compose up -d --build

# 4. Run HTTPS health & readiness smoke checks
curl -fsS https://<staging-domain>/health
curl -fsS https://<staging-domain>/ready
curl -fsS https://<staging-domain>/api/v1/categories >/dev/null
curl -fsS https://<staging-domain>/api/v1/products >/dev/null
```

## 4. Rollback Procedure

1. Identify previous known-good commit SHA and backup timestamp.
2. Re-deploy previous immutable image/SHA:
   ```bash
   git checkout <PREVIOUS_GOOD_SHA>
   docker compose up -d --build
   ```
3. If schema changed incompatibly, run `alembic downgrade <target_rev>` or restore the pre-deploy `pg_dump`.
4. Verify `/health` and `/ready` return HTTP 200 and record deployed SHA + rollback reason.

## 5. Worker & Queue Recovery

- `intel_research_jobs` is persisted in PostgreSQL (`JOB-01`). Restarting API or worker processes does **not** lose queued or running jobs.
- Expired leases (`lease_expires_at < NOW()`) are automatically reclaimed via `DurableResearchJobQueue.reclaim_expired_leases()`.
- Failed jobs support retry via `POST /api/v1/company-intelligence/research/jobs/{job_id}/retry`.
- Running/queued jobs support cooperative cancellation via `POST /api/v1/company-intelligence/research/jobs/{job_id}/cancel`.

## 6. External Blockers for Remote Staging / Production

- No remote server credentials, domain DNS, or TLS host were available in this session.
- `docker`, `psql`, `pg_isready`, and `eas` are not installed on this local Windows workstation PATH.
- CI workflows `.github/workflows/ci.yml` explicitly emit `NO_DEPLOY` rather than echoing fake deployment success.
