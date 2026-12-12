# Release Gates

Updated: 2026-12-12. Production recommendation: **NO-GO**. Staging deployment recommendation: **NO-GO pending isolated infrastructure and explicit deployment approval**.

## Required gates

- [x] GitHub CI on code commit `ea737647526f45913ad6623ec22981a123445686`: run `48948006044` succeeded, including PostgreSQL-backed backend tests, frontend checks, and Playwright E2E.
- [x] Resend webhook security regressions: focused test set passed (19 tests); independent review found no remaining issue.
- [x] Frontend Vinext staging build: local build completed and emitted 23 routes.
- [x] Sellbird MCP route hardening: 42 local adapter/route tests pass; migration `f3a4b5c6d7e8` offline SQL generation verified. Outbound/campaign action metadata, argument keys, operation values, and activation-state toggles are rejected regardless of capability label. Live PostgreSQL upgrade/rollback remains unverified.
- [ ] Full backend test suite against isolated PostgreSQL. Current local attempt: 167 passed, 21 failed, 4 skipped because PostgreSQL at `127.0.0.1:5439` refused connections; Docker engine unavailable.
- [ ] Neon isolated branch current expiry, TLS, role separation, grants, migration upgrade/rollback, and two-tenant read/write isolation evidence.
- [ ] Cloudflare staging Worker, distinct runtime/admin Hyperdrive, R2 bucket and secrets configured. Local staging dry run passed: 36,069.11 KiB uncompressed upload / 9,064.63 KiB gzip, below the documented 64 MiB uncompressed limit; live account bindings remain unavailable.
- [ ] Staging Cron recovery/retry/idempotency verified against the isolated database.
- [ ] Staging Groq real inference and explicit provider-failure path verified.
- [ ] TinyFish ASK research chain for India → UAE basmati, with genuine source evidence, after explicit approval to spend remaining credits.
- [ ] Gmail and Sellbird draft/approval integrations validated using authorized test data; no outbound delivery.
- [ ] Apply and roll back `f3a4b5c6d7e8` on the isolated Neon staging branch before using persisted MCP output schemas.
- [ ] Semantic vector RAG and persistent tenant-scoped memory verified across restart and with cross-tenant isolation.
- [ ] Authenticated two-tenant staging acceptance workflows and screenshots/evidence captured.
- [ ] Backup and recovery tested; deployment rollback documented and validated.
- [ ] Staging deployment approved by user. Production deployment is outside this task and not authorized.

## Current hard blockers

1. No isolated Neon state evidence or staging branch credential path.
2. Cloudflare `agroverse-api-staging` Worker is absent; Hyperdrive IDs are placeholders.
3. Cloudflare R2 is disabled for the account; `agroverse-private-staging` unavailable.
4. `frontend-staging` Pages configuration points at `.next`, while repository target is Vinext Worker.
5. No deployed ASK queue/Cron path for end-to-end staging verification.
6. Local full-suite database tests cannot run without local PostgreSQL/Docker service.
