# Phase 6 — Production Deployment & Infrastructure Report

- **Local Production-Mode Verification:** `next build` + `next start` with `AGROVERSE_LOCAL_PREVIEW_PROXY=true` + `LOCAL_API_PROXY_TARGET=http://127.0.0.1:8001` verified live in Phase 5 (`15/15` `/api/v1/*` requests `HTTP 200`, zero 404s).
- **Remote Public Staging Deployment:** **Not executed** (no remote staging server credentials or cloud deploy tokens accessed).
- **Local Missing Tooling:** `docker`, `redis-server`, `pg_dump`, `java`, `gradle`, `adb`, and `eas` are not installed on this Windows host.
- **Recommended Deployment Topology:** `docker-compose.yml` (`pgvector/pgvector:pg16` + Redis + FastAPI + Next.js behind Caddy/Nginx TLS reverse proxy) plus scheduled `pg_dump` backups.
