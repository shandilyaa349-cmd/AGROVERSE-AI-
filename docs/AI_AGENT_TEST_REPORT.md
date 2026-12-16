# AGROVERSE AI — AI Agent, Ollama, RAG, Memory & MCP Test Report (Pass 4)

**Date:** 2026-12-14  
**Scope:** ASK AI Copilot, Ollama runtime, Document RAG, Persistent Agent Memory, Trade AI PostgreSQL persistence, TinyFish gated connector, and MCP server/client integrations.

---

## 1. Component Status Matrix

| Component | Automated Tests | Live Local Probe Result | Notes / Blockers |
|---|---|---|---|
| **ASK Orchestrator & Jobs** | `test_ask_engine` (`24` passed), `test_ask_api` (`8` passed), `test_ask_dispatch_and_edge_limits` (`4` passed), `test_ask_deep_research_profile` (`9` passed) | **VERIFIED** | Durable states (`queued` -> `running` -> `completed`/`failed`), SSE replay, and depth budgets verified. Background/cron execution requires `app/ask_worker.py`. |
| **Ollama Local Brain** | `test_ask_engine` + `test_pass4_system` | **DAEMON UP / 0 MODELS PULLED** | `GET http://127.0.0.1:11434/api/tags` returned `HTTP 200` with `{"models":[]}`. `/api/v1/diagnostics` reported `ollama.status="connected", installed_models=[]`; `/api/ask/providers/status` reported `ollama.status="degraded", available=false, active_model=null`. Pull `llama3.2:3b` (or configured model) before live local inference. |
| **Document RAG & Embeddings** | `test_ask_documents` (`7` passed), `test_ask_embeddings` (`3` passed) | **VERIFIED (`GET /api/ask/documents` -> `200`)** | Tenant-scoped chunk retrieval & pgvector schema verified locally; `ASK_EMBEDDING_PROVIDER=disabled` by default until an authorized embedding model/endpoint is configured. |
| **Persistent Agent Memory** | `test_agent_memory` (`1` passed), `test_pass4_system` | **VERIFIED (Live `PUT`/`GET`)** | Tenant- and user-scoped `/api/v1/agent-memory` persisted across requests; cross-tenant delete returned `403`/`404`. |
| **Trade AI Persistence & Outreach Approval Gate** | `test_trade_ai` (`14` passed), `test_pass4_system` (`6` passed), `test_outreach_email` (`9` passed) | **VERIFIED (PostgreSQL `b2c3d4e5f6a8`)** | `POST`/`GET /api/v1/trade-ai/research-jobs` persisted in `research_jobs`; `POST /api/v1/trade-ai/outreach-drafts` created `pending_approval` and unapproved `/send` was blocked with `HTTP 409`. |
| **MCP Server & Client / Sellbird** | `test_integration_mcp_routes` (`40` passed), `test_ask_mcp_plugins` (`4` passed), `test_sellbird_mcp` (`10` passed) | **VERIFIED (`GET /api/v1/integrations/catalog` -> `200`)** | `ASKMCPServer.list_tool_definitions()` exposes 8 tools (`ask_search`, `ask_fetch`, `ask_research`, `ask_find_buyers`, `ask_find_suppliers`, `ask_verify_company`, `ask_get_job`, `ask_export_dataset`). `SellbirdMCPAdapter` `REVIEWED_TOOLS = ['prospect_search']`. Live remote Sellbird/MCP workspace remains unconfigured (`ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`). |
| **TinyFish Web Connector** | `test_tinyfish_adapter` (`3` passed), `test_tinyfish_research` (`1 skipped`) | **DISABLED / UNAVAILABLE** | `/api/ask/providers/status` reported `tinyfish.status="disabled", configured=false, mode="off"`. Live test skipped (`TINYFISH_API_KEY` unset); zero synthetic fabrication. |
| **Cloud / Hosted LLMs (OpenAI-compat, Anthropic, NVIDIA NIM)** | Configuration checks in `app/core/config.py` & `ollama_client.py` | **UNCONFIGURED / NOT RUN** | No live external LLM keys were configured or called during Pass 4. |

---

## 2. Guardrails & Provenance Verification

- **Agriculture-Only Enforcement:** Non-agricultural HS codes and categories continue to be rejected (`422`) across matching, catalog, RFQs, and adapters.
- **No Fabrication Under Outage/Unconfigured State:** When Ollama has 0 pulled models or TinyFish/DGFT/GSTIN/APEDA credentials are absent, endpoints report `degraded`, `disabled`, or `unavailable` explicitly.
- **Human-in-the-Loop Outreach Gate:** Automated bulk outreach remains disabled; unapproved outreach drafts cannot be sent (`409 Conflict`).

### 2026-12-15 QA checkpoint

New phone-size browser fixtures check that ASK lead review does not assume consent or commodity data and does not write a draft on open. A synthetic draft is requested only after explicit input. This does not validate live buyer discovery, TinyFish, Gmail delivery, or Ollama reasoning.

---

### 2026-12-14 verification

The local ASK worker completed durable zero-key jobs in the application browser suite. PDF evidence is preserved separately from the narrative and an unknown buyer expiry, legal identity or supplier capacity is not asserted. No live AI or research provider was used in this pass.

---

### 2026-12-13: sourced lead is not opted in

A synthetic ASK buyer prospect with a public email but no verified opt-in or known HS code remained visible and did not become an outreach draft. The corrected browser workflow passed. No AI provider, lead discovery service, email provider or live lead was contacted in this pass.

---

Status summary:

- Deterministic matching and zero-key research fallback: **LIVE locally**, covered by E2E and backend tests.
- ASK orchestration, durable job states, SSE replay, datasets, and monitors: **LIVE locally** when the scheduler/worker is running.
- Gemini/Groq/OpenAI-compatible calls: **NOT LIVE VERIFIED**; no keys were read or printed.
- Workers AI: **NOT VERIFIED**; no binding-backed inference was executed.
- Email generation/drafts: **LIVE locally**, but delivery remained dry-run/local and no email was sent.
- Long-running agent execution: requires `backend/app/ask_worker.py` or an equivalent production scheduler.

The application does not fabricate research when providers are unavailable; results are labeled deterministic/fallback or remain blocked.
