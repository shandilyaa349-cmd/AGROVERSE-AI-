# AGROVERSE AI — Architecture Audit (Pass 4)

**Last Updated:** 2026-12-14  
**Database Head:** `b2c3d4e5f6a8` (PostgreSQL 16 + pgvector, `127.0.0.1:5439` locally)

---

## 1. System Topology

```text
Next.js 16.5.1 (App Router / Turbopack + PWA + Vinext staging target)
  │  24 built routes; data-surface="dark" (#0a0f1e) & data-surface="ask-light" (/ask)
  ▼  Authenticated JSON / SSE (/api/v1/* & /api/ask/*)
FastAPI Backend (backend/app/main.py; uvicorn local :8001, Docker :8000; CF Worker bridge worker.py)
  ├─ Security Middleware (app/security/middleware.py): X-Request-ID, rate limits, concurrency caps, headers
  ├─ PostgreSQL 16 + pgvector (68 tables, 56 RLS-enabled tables, 61 policies, NOBYPASSRLS runtime role)
  ├─ Marketplace & Commerce: catalog, RFQs, quotes, inquiries, orders (ck_order_no_live_payment), verification
  ├─ ASK AI Copilot & Worker (api/ask.py, ask_worker.py): durable jobs, RAG documents, AgentMemory, SSE
  ├─ Trade AI & Outreach (trade_ai/, trade_ai_store.py, outreach.py, crm_campaigns/): DB-backed jobs & drafts
  ├─ Authorized Connectors: registry_connectors.py (DGFT/GSTIN/APEDA), adapters.py (Comtrade/FAOSTAT/APEDA/DGFT)
  ├─ AI & Web Runtimes: Ollama (127.0.0.1:11434), OpenAI-compat/Anthropic/NIM, gated TinyFish, MCP server/client
  └─ Storage & Email: local/S3/R2 private storage (10 MB upload cap), local_inbox/Resend + Svix webhooks
```

---

## 2. Persistence, RLS & Multi-Tenant Architecture

- **Row-Level Security:** Verified on local PostgreSQL 16 (`127.0.0.1:5439`) with `68` total tables, `56` RLS-enabled tables, and `61` policies. Runtime role (`agroverse`) is enforced as `NOSUPERUSER NOBYPASSRLS` and verified at runtime by `GET /ready` and `backend/scripts/ensure_runtime_role.py`.
- **RLS Session Binding:** `app/core/database.py` binds `app.current_user_id`, `app.current_org_id`, `app.current_role`, and `app.bypass_rls` per transaction (`after_begin` listener). `get_admin_session()` uses `AdminSessionLocal` with `bypass=True` only for narrow system operations (e.g., webhook suppressions, public directory reads, OAuth callback exchange) and restores context in `finally` blocks.
- **Pass 4 Trade AI Persistence Upgrade:** `SQLAlchemyResearchJobStore` and `SQLAlchemyOutreachDraftStore` (`backend/app/services/trade_ai_store.py`) persist `ResearchJob` (`mode="trade_ai"`) and `OutreachDraft` (with new `metadata_json` JSONB column in `b2c3d4e5f6a8`) in PostgreSQL, falling back to injected SQLite session factories for isolated unit tests.
- **Payment & Compliance Guardrail:** `OrderRecord` enforces `CheckConstraint("is_live_payment_enabled = false", name="ck_order_no_live_payment")` at the database layer.

---

## 3. AI, RAG, MCP & External Connector Architecture

- **Local-First AI Brain:** Ollama (`OLLAMA_BASE_URL=http://127.0.0.1:11434`, `OLLAMA_MODEL=llama3.2:3b`) remains the primary local LLM runtime, with `AI_PROVIDER=fallback` deterministic agriculture taxonomy/matching available for zero-key operation in dev/test (`AI_ALLOW_DETERMINISTIC_FALLBACK=false` required in staging/production).
- **Document RAG & Agent Memory:** `ask_documents.py` + `ask_embeddings.py` support tenant-scoped document chunking and pgvector embeddings (`nomic-embed-text`), while `/api/v1/agent-memory` persists tenant- and user-scoped memories in `agent_memories`.
- **MCP & Gated Web Search:** `ASKMCPServer` exposes 8 ASK tools (`ask_search`, `ask_fetch`, `ask_research`, `ask_find_buyers`, `ask_find_suppliers`, `ask_verify_company`, `ask_get_job`, `ask_export_dataset`), while `SellbirdMCPAdapter` and `integrations.py` enforce tenant-granted tool scopes, schema-drift checks, and an explicit positive allowlist (`REVIEWED_TOOLS = ['prospect_search']`). `TinyFishClient` remains gated behind `ASK_OPTIONAL_INTEGRATIONS_ENABLED` and `TINYFISH_ENABLED` and reports `disabled`/`unavailable` when unconfigured.
- **Authorized Registry Connectors:** `app/services/registry_connectors.py` implements `DGFTIECConnector`, `GSTINConnector`, and `APEDAConnector` with format validation, SSRF URL validation, bounded timeouts (`8.0s`), structured retries (`2`), 300s TTL caching, and explicit `verified` / `unverified` / `unavailable` status reporting. No CAPTCHA solving or portal scraping is attempted.

---

## 4. Architectural Risks & Technical Debt

1. **Overlapping Outreach Surfaces:** `/api/v1/outreach`, `/api/v1/crm-campaigns`, and `/api/v1/trade-ai/outreach-drafts` coexist; consolidating onto one canonical outreach pipeline is recommended post-Pass 4.
2. **Worker Process Dependency for Background ASK:** `worker_cron` / scheduled monitor rules rely on `backend/app/ask_worker.py` (or `backend/docker-compose.oci.yml`). In serverless Worker mode without a running cron/worker process, queued jobs remain `queued`.
3. **Access Token Lifetime on Logout:** `POST /api/v1/auth/logout` revokes refresh tokens in `refresh_tokens`, while short-lived access JWTs (`30` minutes default) remain valid until `exp` unless a token denylist is introduced.
4. **Unverified Staging/Production Cloud Bindings:** Neon staging branch state, Cloudflare Hyperdrive IDs, R2 bucket provisioning, and live DNS/TLS termination remain external/unverified on this local workstation.
5. **Local Docker Daemon Unavailable:** Docker Desktop/daemon was unavailable during local QA (`docker` CLI absent), so container builds (`backend/Dockerfile`, `frontend/Dockerfile`) and `docker compose config -q` must be validated in GitHub Actions or an environment with Docker running.

### 2026-12-15 QA checkpoint

Retained the existing marketplace UI and API/storage architecture. The browser supplies explicit buyer-request visibility and commercial fields. Other API clients retain the existing default, so this is not a global privacy-policy migration. See [buyer request coverage](RFQ_AUDIENCE_QA.md).

---

### 2026-12-14 verification

ASK now passes structured evidence from the existing job-and-organization scope to the PDF renderer. The report labels and links product evidence, registry checks and observed contacts separately from the model narrative. No UI redesign, new service, or schema migration was required.

---

### 2026-12-13: ASK → Outreach boundary

ASK lead discovery now links to the existing Trade Intelligence review form rather than writing a draft. No recipient or commodity is transferred in the URL, and all form fields start blank. The operator must enter product, HS code and consent evidence and confirm opt-in. The existing API and separate send approval are unchanged.

---

## System map

```text
Next.js App Router / Vinext frontend
        ↓ authenticated JSON/SSE
FastAPI API (local 8001; intended Worker bridge)
  ├─ PostgreSQL / Neon + RLS
  ├─ marketplace, RFQ, quote, order, verification, privacy
  ├─ ASK conversations, durable research jobs, document RAG
  ├─ trade intelligence and deterministic fallback
  ├─ outreach CRM, evidence, approvals, replies, reports
  ├─ Resend/local email adapters
  ├─ Ollama/OpenAI-compatible/TinyFish/MCP adapters
  └─ local/ S3-compatible evidence storage
```

Frontend routes are catalogued in `docs/FEATURE_MATRIX.md`. Backend routers are mounted in `backend/app/main.py`; the Cloudflare entrypoint is `backend/worker.py`.

## Strong boundaries verified locally

- JWT issuer/audience/expiry/type validation and database-backed membership roles.
- Tenant-scoped queries and PostgreSQL RLS configuration.
- Agriculture-only category and HS-code enforcement.
- Evidence-first outreach with explicit approval, suppression, and verified opt-in checks.
- Durable ASK state transitions and lease-based worker claims.
- Local plaintext PostgreSQL is allowed only for loopback development/test; non-local direct PostgreSQL requires verified TLS.

## Architectural risks

1. The current worktree contains substantial untracked outreach/state-machine/migration work. A clean checkout will not match this audited tree until the intended files are committed together.
2. ASK `worker_cron` jobs require a long-running `ask_worker.py` or equivalent scheduled runtime. The Worker source does not yet prove a deployed scheduler.
3. `/outreach` and `/outreach-crm` are overlapping APIs with different send semantics; the product should select one canonical surface.
4. Production Worker bindings, Neon migration revision, and secret values were not read or changed in this audit.
5. RAG currently uses tenant-scoped lexical retrieval; no embedding/vector index was verified.
