# Coolify staging

The `docker-compose.coolify-staging.yml` template runs the web app, API, durable ASK worker, a migration task and private PostgreSQL/pgvector on one Linux server. It uses a separate private S3-compatible bucket for files. It has not been deployed or verified on a VPS.

## Prerequisites

- A Linux VPS with SSH access and adequate disk and memory, a Coolify instance, and access to the intended GitHub `staging` branch.
- Two HTTPS origins for the frontend and API, DNS configured to the server, and a Turnstile widget authorized for the frontend hostname.
- A private staging-only S3-compatible bucket and credentials restricted to that bucket. Configure backups for the database and object storage, then test restoration.
- Generate separate strong JWT and vault secrets and two distinct URL-safe database passwords. Use random hexadecimal passwords for the database because they are embedded in connection URLs. Enter all secrets directly into Coolify's secret environment settings.

## Configure

1. Create a Docker Compose resource from the repository's `staging` branch and select `/docker-compose.coolify-staging.yml`.
2. Set `STAGING_FRONTEND_ORIGIN` and `STAGING_API_ORIGIN` to their full HTTPS origins without trailing slashes. Set the `STAGING_DB_*`, `STAGING_JWT_SECRET`, `STAGING_VAULT_SECRET`, `STAGING_S3_*` and `STAGING_TURNSTILE_*` variables referenced in the file. `STAGING_S3_REGION` defaults to `auto`.
3. Assign the frontend domain to port 3000 and the API domain to port 8000. Keep PostgreSQL, the migration task and the worker private. Configure HTTPS through Coolify's proxy.
4. Deploy manually first. Confirm the migration task exits successfully and the worker logs show it polling. Verify the API `/ready`, frontend login, search, ASK jobs and cross-organization denial with synthetic accounts. Check private file access and backup restoration.
5. Enable automatic deployment only after these checks pass. Back up before migrations and plan rollback using a compatible application image and tested database restore.

This template deliberately disables paid providers, outbound email and outreach. ASK uses deterministic responses until an approved provider configuration is separately verified. The application currently requires an administrative database connection at runtime for internal operations; review and limit its privileges before broader exposure. The migration dependency and Coolify routing must be verified on the actual server.

## Zero-cost local fallback

When no free VPS is available, `docker-compose.local-staging.yml` runs an isolated development-mode stack on loopback ports 3100 and 8100. It uses its own PostgreSQL and file volumes, disabled paid providers and email, and deterministic AI. It does not verify HTTPS, Turnstile, external providers or Coolify routing.

Install Docker Engine and Compose v2 on Linux or in a supported WSL distribution. On Windows, see the [WSL installation guide](https://learn.microsoft.com/windows/wsl/install) and [Docker Engine Ubuntu guide](https://docs.docker.com/engine/install/ubuntu/). Docker Desktop has separate [license terms](https://docs.docker.com/subscription-billing/desktop-license/). No paid subscription is required by Docker Engine.

With a working Docker CLI on Windows, run `.\scripts\start_docker_staging.ps1` from the repository root. Within WSL or Linux, run `bash scripts/start_docker_staging.sh`. The launcher creates an ignored local secrets file once. Keep it private and preserve it with the database volumes. Neither launcher deletes existing data.

Use `docker compose --env-file .env.docker-staging.local -f docker-compose.local-staging.yml logs` to inspect service status. Avoid sharing logs containing private data. Stop the stack with the same command prefix followed by `stop`.
