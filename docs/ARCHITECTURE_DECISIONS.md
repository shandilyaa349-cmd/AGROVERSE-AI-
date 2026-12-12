# Architecture Decisions

Updated: 2026-12-12. These decisions build on the accepted hardening plan and the first acceptance workflow: Indian basmati rice exported India → UAE.

## ADR-001: durable research execution

**Decision:** Persist ASK/research jobs in PostgreSQL and process bounded batches from a five-minute Cloudflare Cron trigger. Keep HTTP request handlers limited to enqueue/status responses. Use existing database lease, retry and idempotency behavior; verify recovery using an isolated staging database before release.

**Status:** Repository implementation is present (`backend/app/services/ask_dispatch.py`, `backend/app/services/scheduler_tick.py`, `backend/worker.py`). Runtime evidence is local-only; staging Cron cannot be exercised until the Worker and Hyperdrive resources exist.

## ADR-002: isolated staging topology

**Decision:** Use distinct runtime and administrative database roles and distinct Hyperdrive bindings. Staging Worker name is `agroverse-api-staging`; private object storage is `agroverse-private-staging`; frontend Worker target is `frontend-staging`. The frontend is built via the repository's Vinext/Cloudflare adapter, not Pages `.next` output.

**Status:** Configuration scaffolding exists. Hyperdrive IDs are placeholders; Worker is absent; R2 is not enabled. No deployment performed.

## ADR-003: AI provider safety

**Decision:** Staging uses the configured Groq-compatible provider when a staging credential is authorized. Local Ollama is for local development only. Deterministic/mock fallback remains disabled for live inference; provider failure must be explicit.

**Status:** Ollama local inference and embedding endpoints were exercised. No staging Groq request was made or verified.

## ADR-004: email delivery

**Decision:** Verify Resend webhooks using Svix signatures over the exact raw request body, enforce a bounded body size and timestamp tolerance, and do not accept a custom shared-secret header as a substitute. Sending stays behind human approval.

**Status:** Implemented locally and focused tests pass; staging signing secret and live webhook not verified.

## ADR-005: trade-lane acceptance scope

**Decision:** Anchor acceptance on Indian basmati rice to UAE. Trade facts and contacts must carry source URLs and timestamps; unknown fields remain unknown. Synthetic tenant fixtures are labeled and never presented as discovered market data.

**Status:** Scope accepted. Live research run remains blocked pending deployed ASK pipeline and explicit permission to consume TinyFish credit.
