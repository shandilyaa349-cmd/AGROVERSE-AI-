# AGROVERSE AI — Feature Gap Analysis (Pass 4)

**Date:** 2026-12-14  
**Scope:** End-to-end audit across FastAPI backend (`D:\AGO AI\Aggro-AI\backend\`), Next.js 16.5.1 frontend (`D:\AGO AI\Aggro-AI\frontend\`), DevOps/CI configs, and live local verification (`127.0.0.1:5439`, `:8001`, `:3001`).

> [!IMPORTANT]
> Statuses below reflect directly observed code, migrations, and Pass 4 verification evidence. External APIs and cloud hosting without live credentials remain explicitly marked `UNAVAILABLE` or `BLOCKED` and are never simulated as live.

---

## 1. Feature & Integration Coverage Matrix

| Domain / Capability | Implemented Surfaces | Pass 4 Status | Observed Gaps / External Blockers |
|---|---|---|---|
| **Core Marketplace (Free Discovery)** | `/`, `/categories`, `/products`, `/products/[id]`, `/suppliers`, `/buyers`, `/companies/[id]`, `/shortlist` | **VERIFIED (Local)** | Core discovery, filtering, shortlisting, CSV + Markdown exports, and inquiries work with zero API keys. |
| **Trade Lifecycle (RFQs, Quotes, Orders, Shipments)** | `/rfqs`, `/rfqs/[id]`, `/orders`, `/orders/[id]`, `/inquiries`, `backend/app/api/v1/rfqs.py`, `orders.py`, `messaging.py` | **VERIFIED (Local)** | `ck_order_no_live_payment` enforced at PostgreSQL schema level; payment, escrow, freight, and customs execution intentionally disconnected. |
| **ASK AI Copilot & Orchestrator** | `/ask`, `backend/app/api/ask.py`, `app/ask_worker.py`, `app/trade_ai/ask/orchestrator.py` | **VERIFIED (Local)** | Requires `app/ask_worker.py` (or worker scheduler) for background/cron runs; live local Ollama daemon responded (`200`), but `0` models were pulled in the test environment (`ollama.status="degraded"` in `/api/ask/providers/status`). |
| **Document RAG & Persistent Agent Memory** | `GET /api/ask/documents`, `/api/v1/agent-memory`, `ask_documents.py`, `ask_embeddings.py` | **VERIFIED (Local)** | pgvector migrations applied (`d1e2f3a4b5c6`, `f4b5c6d7e8f9`), lexical + tenant-scoped RAG & `AgentMemory` CRUD verified; staging Neon pgvector / embedding endpoint remains unverified (`ASK_EMBEDDING_PROVIDER=disabled` by default). |
| **MCP & Optional Integrations** | `/api/v1/integrations/*`, `ask/mcp_server.py`, `ask/mcp_client.py`, `services/sellbird_mcp.py` | **VERIFIED (Contract)** | `ASKMCPServer` exposes 8 tools; `SellbirdMCPAdapter` reviewed allowlist contains `['prospect_search']`. Live Sellbird workspace/API and remote MCP servers are unconfigured (`ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`). |
| **TinyFish Live Web Adapter** | `backend/app/trade_ai/ask/tinyfish_client.py`, `services/tinyfish_research.py` | **GATED / UNAVAILABLE** | Properly gated behind `ASK_OPTIONAL_INTEGRATIONS_ENABLED` + `TINYFISH_ENABLED` + `TINYFISH_API_KEY`; returns `disabled` / `off` without fabrication. 1 live test skipped because `TINYFISH_API_KEY` is unset. |
| **Trade Intelligence & Outreach** | `/trade-intelligence`, `/outreach`, `services/trade_ai_store.py`, `outreach.py`, `crm_campaigns/` | **VERIFIED (Local)** | Pass 4 replaced in-memory `ResearchJobRunner` and `OutreachDraftService` stores with PostgreSQL-backed `SQLAlchemyResearchJobStore` and `SQLAlchemyOutreachDraftStore` (`b2c3d4e5f6a8`). Two overlapping outreach surfaces (`/api/v1/outreach` and `/api/v1/crm-campaigns` + `/api/v1/trade-ai/outreach-drafts`) still coexist. |
| **Verification Connectors (DGFT IEC / GSTIN / APEDA e-RCMC)** | `/verification`, `/admin`, `api/v1/verification.py`, `services/registry_connectors.py` | **VERIFIED (Local / Unavailable External)** | Structured connectors, retries, TTL cache, format checks, and timestamps (`checked_at`, `verified_at`) implemented. Without partner/API-Setu credentials (`DGFT_REGISTRY_*`, `GSTIN_REGISTRY_*`, `APEDA_REGISTRY_*`), `/check` cleanly returns `unavailable` with official portal links; zero CAPTCHA bypass. |
| **Transactional Email & Webhooks** | `api/v1/email.py`, `core/resend_webhook.py`, `services/email.py` | **VERIFIED (Local)** | Svix `whsec_` signature verification and `MAX_UPLOAD_BYTES` streaming cap verified; local inbox used in dev (`EMAIL_BACKEND=local_inbox`). Live Resend delivery blocked on operator domain & API key. |
| **Auth, RBAC, Turnstile, Privacy & Diagnostics** | `/auth/*`, `/privacy`, `/notifications`, `/dashboard`, `/diagnostics`, `/api/v1/diagnostics` | **VERIFIED (Local)** | Argon2 + PyJWT + PostgreSQL RLS (`56` tables, `61` policies) verified. `01..07` E2E specs require `E2E_DEMO_PASSWORD` (unset in verifier env); production Turnstile/R2/DNS/TLS remain blocked on external provisioning. |
| **Optional Premium Services Notice** | `frontend/src/components/PremiumServicesBanner.tsx` on `/trade-intelligence`, `/outreach`, `/shortlist`, `/products` | **VERIFIED (UI)** | Informational notice only; no billing/checkout/payment processing exists (by design). |

---

## 2. Pass 4 Gaps Closed vs. Remaining Gaps

### Closed in Pass 4
1. **In-memory Trade AI persistence gap:** `main.py` previously mounted `ResearchJobRunner` and `OutreachDraftService` with in-memory stores. Pass 4 wired `SQLAlchemyResearchJobStore` and `SQLAlchemyOutreachDraftStore` with Alembic revision `b2c3d4e5f6a8` (`outreach_drafts.metadata_json`, `verification_records.checked_at`) and SQLite test fallback.
2. **External registry verification state gap:** Added `app/services/registry_connectors.py`, `GET /api/v1/verifications/connectors/status`, `POST /api/v1/verifications/{id}/check`, and frontend badges/timestamps on `/verification` and `/admin` explicitly distinguishing `verified`, `unverified`, and `unavailable`.
3. **Operational diagnostics & DevOps gaps:** Added `GET /diagnostics` and `/api/v1/diagnostics`, hardened `backend/Dockerfile` (non-root `appuser`, pinned `python:3.12-slim-bookworm`, `HEALTHCHECK`), `frontend/Dockerfile` (`node:22-alpine3.21`, `HEALTHCHECK`), `docker-compose.yml` (full env var parity + `frontend`/`searxng` healthchecks), and `.github/workflows/ci.yml` (`ruff check app tests`, `npm run test:auth`, expanded secret scan, readiness + API smoke gates, `docker-compose.oci.yml` validation).
4. **Frontend `/ask` & export UX gaps:** Fixed silent `.catch(() => [])` in `AskDrawers.tsx`, added empty-submit validation and Browser `Click` action in `AskComposer.tsx`, surfaced `source_url` links and download confirmation notices in `AskResultsPane.tsx`, and standardized CSV/Markdown exports (`src/lib/export-utils.ts`).

### Remaining Open Gaps
1. **External provider credentials & live contracts:** DGFT/GSTIN/APEDA registry APIs, Resend live sending, Cloudflare R2, Cloudflare Turnstile live keys, TinyFish live key, Sellbird MCP workspace, and Gmail OAuth mailbox remain unconfigured/unverified against live external endpoints.
2. **Local Ollama model pull:** Local Ollama daemon is running on `127.0.0.1:11434`, but `models: []` (0 models pulled during Pass 4 QA), leaving live LLM synthesis degraded until a model (e.g., `llama3.2:3b` or `qwen3:4b`) is pulled.
3. **Overlapping outreach APIs & Docker daemon validation:** `/api/v1/outreach`, `/api/v1/crm-campaigns`, and `/api/v1/trade-ai/outreach-drafts` remain separate routes; Docker CLI/daemon was not available on the Windows verification host to run `docker compose build` or `docker compose config -q` locally.
4. **Full E2E `01..07` execution with `E2E_DEMO_PASSWORD`:** `08-marketplace-regressions.spec.ts` (`11/11`) and multi-viewport live journeys passed, while `01..07` require `E2E_DEMO_PASSWORD` to be supplied in the runner environment.
