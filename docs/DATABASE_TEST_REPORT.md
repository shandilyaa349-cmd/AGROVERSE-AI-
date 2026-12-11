# Database and migration report — 2026-12-12

## Local evidence

- PostgreSQL 16.x was reachable at `127.0.0.1:5439`.
- Alembic upgrade completed successfully and the local schema was at the current head.
- `/ready` reported database and admin-database connectivity.
- Backend suite: 164 passed, 2 skipped.
- Development loopback plaintext is explicitly scoped to `APP_ENV=development|test`; non-local direct pg8000 requires certificate and hostname verification.

## Release blockers

- Docker Desktop Linux engine was unavailable, so container integration was not verified.
- Current worktree contains untracked outreach/rate-limit migrations; clean-checkout reproducibility is not established until the intended files are staged together.
- Neon migration revision and role privileges were not read or changed. Do not deploy code dependent on unverified Neon schema state.
