# AGROVERSE AI — Bug Tracker (Pass 4)

**Last Updated:** 2026-12-14

| ID | Priority | Component | Finding | Status | Verification / Notes |
|---|---|---|---|---|---|
| **P4-001** | P1 | `backend/app/main.py`, `services/trade_ai_store.py` | `ResearchJobRunner` and `OutreachDraftService` used in-memory stores (`InMemoryResearchJobStore`, `_drafts`, `_opt_out_contacts`) | **FIXED** | Replaced with PostgreSQL-backed `SQLAlchemyResearchJobStore` and `SQLAlchemyOutreachDraftStore` (`b2c3d4e5f6a8`), with SQLite test fallback; verified in `test_pass4_system` (`6/6`). |
| **P4-002** | P1 | `services/trade_ai_store.py`, `test_pass4_system.py` | `EmailSuppression` field mismatch (`email` vs `normalized_email`/`provider`) and admin session insert failure | **FIXED** | Updated `add_opt_out` to call `record_email_suppression(...)`; full `pytest -q` passed (`285 passed, 3 skipped`). |
| **P4-003** | P1 | `api/v1/auth.py` | `check_turnstile_if_applicable` only checked `APP_ENV == "production"`, leaving `staging` unenforced if `TURNSTILE_ENFORCE` omitted | **FIXED** | Aligned `auth.py` Turnstile check with `staging` & `production`. |
| **P4-004** | P2 | `security/ask_guards.py` | `VaultCrypto.__init__` checked `ASK_VAULT_MASTER_KEY` while `config.py`/`.env.example` use `VAULT_MASTER_KEY` | **FIXED** | Added `VAULT_MASTER_KEY` fallback in `VaultCrypto.__init__`. |
| **P4-005** | P2 | `trade_ai/adapters.py` | `APEDAAdapter._perform_live_fetch` and `DGFTAdapter._perform_live_fetch` omitted `validate_public_url` before `httpx.get` | **FIXED** | Added `validate_public_url` checks matching `providers.py` and `registry_connectors.py`. |
| **P4-006** | P1 | `frontend/src/app/ask/page.tsx`, `AskDrawers.tsx`, `AskComposer.tsx` | TS mismatch on `uploaded_document` citation, silent `.catch(() => [])` in tool inspection, missing Browser `Click` button, and stale state on conversation delete | **FIXED** | Fixed across `/ask` components; `eslint` (`0` errors) and `next build` (`24` routes) passed. |
| **P4-007** | P1 | `frontend/src/app/verification/page.tsx`, `admin/page.tsx` | Verification UI lacked external connector `Unavailable` distinction and `/admin` hardcoded DGFT `source_url` on moderation | **FIXED** | Wired `/verifications/connectors/status` and `/verifications/{id}/check`; preserved record `source_url`. |
| **P4-008** | P1 | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` | Unpinned Docker base tags, root user in `backend/Dockerfile`, missing `HEALTHCHECK`, missing env vars in compose/example, `ruff` skip & missing `test:auth` in CI | **FIXED** | Pinned `python:3.12-slim-bookworm` & `node:22-alpine3.21`, added non-root `appuser`, added `HEALTHCHECK`s, synced env vars, and fixed CI gates. |
| **P4-009** | P2 | `backend/tests/test_ask_mcp_plugins.py` | Cold `mcp` import timeout in full pytest run | **FIXED** | Added timeout headroom; `test_ask_mcp_plugins` (`4/4`) passed in full `pytest` run. |
| **P4-010** | P1 | Local Environment (`Ollama`) | Ollama daemon is running on `127.0.0.1:11434`, but `0` models are pulled (`models: []`), leaving `/api/ask/providers/status` `ollama.status="degraded"` | **OPEN (Env Setup)** | Run `ollama pull llama3.2:3b` (and `nomic-embed-text` for embeddings) on host/staging before live LLM QA. |
| **P4-011** | P1 | External Providers & Infra | DGFT/GSTIN/APEDA partner APIs, Resend live domain, Cloudflare R2/Hyperdrive/Worker/Pages, Neon staging branch, TinyFish live key, Sellbird MCP, and Docker daemon unprovisioned | **BLOCKED (External)** | Documented as `unavailable` / `BLOCKED` in `PRODUCTION_READINESS.md`; zero fabrication. |
| **P4-012** | P2 | `tests/e2e/specs/01..07` | Full `01..07` E2E specs require `E2E_DEMO_PASSWORD` (unset in QA shell) | **OPEN (QA Run)** | `08-marketplace-regressions.spec.ts` (`11/11`) and 16-route live multi-viewport sweep passed; run `01..07` in CI or with `E2E_DEMO_PASSWORD` set. |
| **P4-013** | P2 | `backend/app/api/v1/outreach.py`, `crm_campaigns/` | Overlapping outreach APIs (`/outreach`, `/crm-campaigns`, `/trade-ai/outreach-drafts`) | **OPEN (Tech Debt)** | Functional and tenant-isolated; consolidate post-Pass 4. |
| **P4-014** | P2 | `docker-compose.yml` (`searxng`) | Optional `ask-search` profile still uses `searxng/searxng:latest` and Docker CLI was absent locally (`PyYAML` also absent in `.venv`) | **OPEN (DevOps)** | Pin `searxng` tag/digest before enabling profile; validate `docker compose config -q` in CI / Docker-enabled host. |

### 2026-12-15 QA checkpoint

Buyer-request form accepted a title alone and silently filled rice, volume, lane and delivery terms while sharing the request. Reproduced on the previous form; fixed in the candidate and covered by the local end-to-end regression. Separately, a clean Playwright workspace lacked its Node/TypeScript declarations; the candidate declares and locks the test-only dependencies.

---

### 2026-12-14 verification

AUD-013: PDF export dropped structured product, registry and contact source links. Reproduced through the authenticated endpoint; fixed and verified with extracted text, link targets and cross-organization access checks. AUD-014: the MCP stdio regression could select system Python; fixed the test fixture path and reran the full backend suite.

---

### 2026-12-13 findings (local changes, not pushed)

| ID | Priority | Finding | Retest |
|---|---|---|---|
| AUD-011 | P1 | ASK treated a public email as opt-in and invented a default rice HS code. The draft form also defaulted opt-in and product. | Reproduced in Chromium; after fix, ASK creates no draft, fields start blank, and confirmed synthetic details produce only one draft request. |
| AUD-012 | P1 | Hosted database acceptance check could pass with incomplete grants or without any readable private fixture. | PostgreSQL 16.16 synthetic checks passed after adding distinct identities, individual grants and positive/negative checks for two private fixture documents. Hosted Neon not tested. |

---

| ID | Priority | Finding | Action/status |
|---|---:|---|---|
| AUD-001 | P1 | Local pg8000 attempted TLS against the documented plaintext loopback cluster | Fixed in `backend/app/core/database.py`; regression tests pass |
| AUD-002 | P1 | Browser E2E clicked before client hydration and submitted `/auth/login?` | Fixed test synchronization and `allowedDevOrigins`; targeted and full E2E pass |
| AUD-003 | P1 | Outreach accepted a source company by global ID without tenant ownership check | Fixed in standard outreach and CRM service; regression tests pass |
| AUD-004 | P1 | Production frontend could silently use `127.0.0.1` when API env was missing | Fixed to fail fast in production builds; build passes with configured local env |
| AUD-005 | P1 | Outreach/state-machine/migration files are untracked in the current checkout | Release blocker; stage intended files together before deployment |
| AUD-006 | P1 | Worker scheduler and separate admin Hyperdrive binding are not verified | Blocked on deployment configuration; no production change made |
| AUD-007 | P1 | Live Neon revision/roles/secrets were not verified | Blocked intentionally; no production database access used |
| AUD-008 | P2 | `/outreach` and `/outreach-crm` overlap | Design consolidation required; no destructive merge made |
| AUD-009 | P2 | Lexical RAG is implemented, but embeddings/vector retrieval are absent | Documented gap; no fabricated semantic capability claimed |
| AUD-010 | P2 | External provider health is configuration-oriented, not live-contract proof | Documented as unverified; no external calls made |
