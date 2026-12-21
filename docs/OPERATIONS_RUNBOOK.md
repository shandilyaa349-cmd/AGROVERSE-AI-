# AGROVERSE AI — Operations Runbook

**Last Updated:** 2026-12-08
**Branch:** `staging`

## 1. Environments & Service Topology

| Environment | Frontend URL | Backend API URL | PostgreSQL | Object Storage | AI Provider |
|---|---|---|---|---|---|
| Local Dev (Verified Host) | `http://127.0.0.1:3001` | `http://127.0.0.1:8001/api/v1` | Local PG 16 (`127.0.0.1:5439`, data: `d:\AGO AI\.local-pgdata`) | `./backend/storage_data` | Deterministic fallback (or local Ollama) |
| Docker Compose (Standard) | `http://localhost:3000` | `http://localhost:8000/api/v1` | `postgres:16-alpine` service (`5432:5432`) | `agroverse_storage` volume | Configured via `.env` |
| Public Production | Unprovisioned (`BLOCKED`) | Unprovisioned (`BLOCKED`) | Managed PostgreSQL (TBD) | Private S3 / R2 (TBD) | Configured via secrets |

> Note: On the verification workstation, host ports `3000` and `8000` were occupied by an unrelated process (`D:\AGG\`), so local live verification ran on `:3001` and `:8001`.

---

## 2. CI/CD Runner Limits, Storage Limits & Rollback

### GitHub Actions Limits & Controls (`.github/workflows/ci.yml`)
- **Jobs:** `secret-scan` (10m), `backend-ci` (20m, PG 16 service), `frontend-ci` (20m), `e2e-playwright` (30m, PG 16 service), `docker-compose-validate` (10m), and `deploy-gate-manual` (`main` push only, `environment: production`).
- **Concurrency:** `cancel-in-progress: true` per workflow + ref to avoid redundant runner consumption.
- **Artifact Storage Retention:** Playwright HTML reports and responsive viewport screenshots are capped at `retention-days: 7` (staying well within GitHub Free's 500 MB storage allowance).
- **Runner Quotas:** Standard GitHub-hosted `ubuntu-latest` runners (free on public repos; 2,000 Linux minutes / $12 compute allowance on private GitHub Free repos). Playwright installs `chromium` only to minimize runner time.
- **Credential & Environment Protection:** Workflow defaults to `permissions: contents: read`; `deploy-gate-manual` requires GitHub Environment protection with **Required Reviewers** on `production`; CI jobs use ephemeral `ci-ephemeral-*` secrets only.

### Rollback Procedure
1. **Application Rollback (Git / Docker):**
   - Inspect recent commits/tags: `git log --oneline -n 10` and `git tag -l`.
   - Revert commit (`git revert <sha>`) or deploy previous known-good tag (`git checkout <tag>` and `docker compose up -d --build`).
2. **Database Schema Rollback (Alembic):**
   - **Always execute a backup before schema changes** (Section 3).
   - If backward-compatible: `cd backend; .\.venv\Scripts\alembic.exe downgrade -1`.
   - If data-destructive: restore the pre-migration PostgreSQL backup using `scripts/backup_restore.ps1`.
3. **CI Gate Enforcement:**
   - All five prerequisite jobs (`secret-scan`, `backend-ci`, `frontend-ci`, `e2e-playwright`, `docker-compose-validate`) are required before `deploy-gate-manual`. Any non-zero exit code (such as `ruff check .` exit 1) halts the pipeline.

---

## 3. Backup & Restore Procedures (`scripts/backup_restore.ps1`)

- **Database backups:** Logical dump (`pg_dump -Fc`) stored outside the Git repository (`d:\AGO AI\.local-backups\`).
- **Object storage backups:** Development uses an independent copy + SHA-256 manifest of `backend/storage_data` (private verification evidence & email inbox are NOT inside PostgreSQL dumps). Production S3/R2/MinIO buckets require provider versioning, lifecycle/retention, and an independent backup policy; never rely on the app server filesystem.
- **Secrets/Config:** Managed outside Git in `.env` or deployment secret manager. For public production, set `APP_ENV=production`, provide `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`, and confirm `/api/v1/security/posture` reports `turnstile_mode=live`, `turnstile_enforce=true`, and `turnstile_fail_closed=true`.
- **RPO / RTO Targets:**
  - **RPO:** 24 hours (daily scheduled backup + mandatory pre-migration snapshot).
  - **RTO:** 60 minutes (isolated PG restore + object directory restore + app restart + `/ready` check).
- **Verified Rehearsal Command:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File "d:\AGO AI\Aggro-AI\scripts\backup_restore.ps1" `
    -Action rehearse -PgPort 5439 -PgUser agro_admin -PgPassword agroverse_admin_pass `
    -SourceDb agroverse_db -RestoreDb agroverse_restore_verify `
    -StorageDir "d:\AGO AI\Aggro-AI\backend\storage_data"
  ```
- **Observed Post-V2.5 Rehearsal Evidence (`2026-12-09T03:59:31Z`):**
  - Artifact: `d:\AGO AI\.local-backups\backup_20261209T035931Z\rehearsal_verification.json`
  - Result: `status: PASS` — **54/54 PostgreSQL tables** row-count matched, **92/92 object storage files (`34,629` bytes)** SHA-256 matched, `0` mismatches.

---

## 4. Health, Monitoring & Incident Response

- **Endpoints:** `GET /health` (`{"status":"ok","service":"AGROVERSE AI"}`) is process health only. `GET /ready` (`{"status":"ready","database":"connected"}`) verifies PostgreSQL connectivity and confirms the runtime role is a non-superuser with `NOBYPASSRLS`; it returns `503` when either dependency check fails.
- **Local preview** — Run `.\scripts\start_preview.ps1` in PowerShell from the repository root. It starts the existing local PostgreSQL cluster on `5439`, applies migrations, and starts the API on `8164`, the ASK worker, and Next.js on `3164`. Open [the preview](http://localhost:3164). The API accepts both loopback hostnames for this port. The launcher reuses running services. On a cold start it builds the frontend with the local API address. Logs are in `tmp\preview` and `tmp\postgres-startup.log`. It uses local email and file storage. ASK may read public research sources. To populate a new local database with fixtures, supply the isolated `DEMO_SEED_PASSWORD` before launching the API.
- **Local app** — Run `.\scripts\start_local.ps1` from the repository root. It starts the full local preview on ports `3001` and `8001` using PostgreSQL on `5439`. Use `-ApiOnly` for the API and worker alone or `-PrepareOnly` for migrations and vault setup.
- **Local research testing** — The preview launcher sets `LOCAL_RESEARCH_TEST_ALLOWANCE=1000` unless already configured. This raises the monthly research allowance only in development with both database URLs on loopback. Daily safety limits still apply. The billing screen labels this allowance. Set `$env:LOCAL_RESEARCH_TEST_ALLOWANCE='0'` before starting to test normal plan limits. Restart the API and worker to apply changes. Other environments ignore this setting.
- **Docker startup:** `docker compose up --build` waits for the PostgreSQL healthcheck before starting the backend. The backend container is considered healthy only when `/ready` succeeds, so the frontend does not start against an unavailable database.
- **Runtime role:** Docker runs `backend/scripts/ensure_runtime_role.py` before migrations. It creates or hardens the configured application role as `NOSUPERUSER NOBYPASSRLS`, then grants only database/schema access needed by the application.
- **Structured Logs:** JSON format with `X-Request-ID`, `duration_ms`, and automatic redaction of JWTs, DB passwords, provider keys, and PII.
- **Incident Triage:**
  1. Correlate errors via `X-Request-ID` in structured backend logs.
  2. On abuse/AI cost spike: verify `429` rate-limiter / `org_quotas` caps; set `AI_PROVIDER=fallback` to keep core marketplace operating at $0 AI cost.
  3. On DB/storage corruption: verify PostgreSQL cluster (`D:\pgsql16\bin\pg_ctl.exe -D "d:\AGO AI\.local-pgdata" status`) and restore latest verified backup.

---

## 5. Secret Rotation Procedure

1. Generate a new 32+ byte `JWT_SECRET_KEY`.
2. Update `.env` (or secret manager) and restart the backend (`uvicorn` / `docker compose restart backend`).
3. Verify `/health` and `/ready`, confirm old JWTs return `401`, and run `pytest tests/test_security_integration.py`.
4. For external keys (`RESEND_API_KEY`, `TURNSTILE_SECRET_KEY`, `OPENAI_COMPAT_API_KEY`), issue the replacement key first, update runtime secrets, verify health, then revoke the old key.
