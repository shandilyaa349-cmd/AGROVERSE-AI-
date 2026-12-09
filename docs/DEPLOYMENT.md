# AGROVERSE production deployment

There is no public AGROVERSE deployment provisioned in this repository yet. The local Docker and Next.js builds are deployment-ready, but a real launch still requires external hosting accounts, a domain, DNS access, managed PostgreSQL, private object storage, and production secrets.

## Recommended topology

```text
Browser ── HTTPS ──> Vercel / Node host (Next.js frontend)
                         │ CORS: https://app.yourdomain.com
                         ▼
                    api.yourdomain.com
                    FastAPI container
                     │       │
                     ▼       ▼
             Managed PostgreSQL   Private S3/R2/MinIO
```

Use separate public origins such as `app.yourdomain.com` and `api.yourdomain.com`. Terminate TLS at the hosting edge or reverse proxy, redirect HTTP to HTTPS, and enable provider uptime/error alerts.

## Frontend deployment

For Vercel or another Node-compatible host:

1. Import the repository and set the project root to `frontend`.
2. Build with `npm ci` followed by `npm run build`.
3. Set the build-time variables:

```env
NEXT_PUBLIC_API_URL=https://api.yourdomain.com/api/v1
NEXT_PUBLIC_TURNSTILE_SITE_KEY=...
```

4. Attach `app.yourdomain.com` and require HTTPS.

`NEXT_PUBLIC_*` values are public browser configuration. Never put database, JWT, S3, Resend, or Turnstile secret values in them.

## Backend deployment

Deploy `backend/Dockerfile` to a managed container/VPS service. The image starts by creating the runtime role, applying Alembic migrations, and serving on port `8000`. Configure a health check for `/health` and a readiness check for `/ready`; route traffic only when readiness is successful.

Required production configuration includes:

```env
APP_ENV=production
DEBUG=false
FRONTEND_URL=https://app.yourdomain.com
CORS_ORIGINS=https://app.yourdomain.com
DATABASE_URL=postgresql+psycopg2://<runtime-role>:<password>@<managed-db-host>/<db>
DATABASE_ADMIN_URL=postgresql+psycopg2://<migration-role>:<password>@<managed-db-host>/<db>
JWT_SECRET_KEY=<long-random-secret>

STORAGE_BACKEND=s3
S3_ENDPOINT_URL=<private-r2-or-minio-endpoint-or-empty-for-aws>
S3_BUCKET_NAME=agroverse-private
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
S3_REGION=auto

EMAIL_BACKEND=resend
RESEND_API_KEY=...
EMAIL_FROM=notifications@yourdomain.com
EMAIL_DOMAIN_VERIFIED=true
EMAIL_WEBHOOK_SECRET=...
EMAIL_UNSUBSCRIBE_URL=https://app.yourdomain.com/email/unsubscribe

TURNSTILE_SITE_KEY=...
TURNSTILE_SECRET_KEY=...
TURNSTILE_ENFORCE=true
```

The production preflight rejects local database hosts, localhost CORS, weak/default JWT secrets, local filesystem storage, local email, missing Turnstile keys, and missing HTTPS frontend configuration. Production also skips demo seeding by design; only development, test, and staging seed fixtures.

## Database and migrations

Provision managed PostgreSQL 16 with separate runtime and migration/admin credentials. The runtime role must be `NOSUPERUSER NOBYPASSRLS`. Run `alembic upgrade head` during the controlled release before routing traffic. Do not run demo seed data in production.

## DNS, HTTPS, and monitoring

Create DNS records for the frontend and API hosts, verify certificates, and configure:

- HTTP-to-HTTPS redirect and HSTS at the edge.
- API uptime checks for `/health` and `/ready`.
- Alerts for 5xx rate, readiness failures, database connections, storage failures, email provider failures, and Turnstile outages.
- Centralized redacted logs with request IDs and retention appropriate to the business.
- Database and object-storage backups with a restore rehearsal.

## Release smoke test

After secrets and DNS are configured, verify:

```text
GET https://api.yourdomain.com/health              -> 200
GET https://api.yourdomain.com/ready               -> 200
POST /auth/register and /auth/login                -> Turnstile enforced
Create RFQ -> quote -> accepted order              -> succeeds
Upload evidence -> authorized short-lived download -> succeeds
Cross-tenant/anonymous file download               -> denied
```

The repository can validate the application and container locally, but it cannot create the public DNS, provider resources, certificates, or secret values without authorization to those external services.
