# AGROVERSE AI — Trade Data, ASK & Section 7 AI Adapters (`backend/app/trade_ai/`)

See [AI provider routing and setup](AI_PROVIDERS.md) for workspace model
selection, budget controls, recovery, comparison and local verification.
See [Agricultural model fine-tuning](AGRICULTURAL_FINE_TUNING.md) for the
optional offline LoRA training tool and its evaluation limitations.
See [AI Workspace](AI_WORKSPACE.md) for reusable agents, schedules and report controls.

**Owner:** Role 4 (Trade Intelligence & AI)  
**Date:** 2026-12-08  
**Branch:** `staging`

---

## 1. Architecture Overview

The `app.trade_ai` package isolates trade-data adapters, agricultural HS taxonomy enforcement, buyer-supplier matching, optional AI inference, manually gated outreach drafting, the V2.5 ASK 6-role research runtime (`app.trade_ai.ask`), and Section 7 plugins/MCP connectors.

| Module | Responsibility | Key Exports |
|---|---|---|
| `taxonomy.py` | Strict agriculture-only categories & HS validation | `AgricultureTaxonomy`, `validate_agricultural_item`, `resolve_hs_suggestions` |
| `adapters.py` | Authorized trade data adapters + rate limits + provenance | `APEDAAdapter`, `DGFTAdapter`, `UNComtradeAdapter`, `FAOSTATAdapter`, `OptInDirectoryAdapter`, `TradeDataAdapterRegistry` |
| `ingestion.py` | Durable aggregate-flow upsert with audit metadata | `persist_aggregate_flows`, `IngestionSummary` |
| `matching.py` | Explainable RFQ / buyer / supplier multi-factor scoring | `MatchingEngine`, `matching_service` |
| `research_runner.py` | Tenant-isolated queued research job execution | `ResearchJobRunner`, `ResearchJobStore`, `InMemoryResearchJobStore` |
| `ai_adapter.py` | Optional Ollama / OpenAI-compatible + zero-key fallback | `AIAdapterManager`, `OllamaAIAdapter`, `OpenAICompatibleAIAdapter`, `DeterministicFallbackAIAdapter` |
| `outreach.py` | Single-recipient outreach drafts with manual approval gate | `OutreachDraftService`, `OutreachTransport`, `LocalOutboxTransport` |
| `router.py` | FastAPI `APIRouter` and dependency container | `create_trade_ai_router`, `TradeAIDependencies`, `TradeAIContext`, `router` |
| `ask/ollama_client.py` | Local Ollama `/api/chat` tool-calling + multilingual deterministic planner | `OllamaChatClient`, `DeterministicASKPlanner`, `DEFAULT_ASK_OLLAMA_MODEL` |
| `ask/providers.py` | Search (SearXNG/curated), Fetch (SSRF/cap 10), Section 5.7 Registry, Datasets (CSV/XLSX/JSON), Monitors | `SearchProvider`, `FetchProvider`, `RegistryProvider`, `DatasetRunner`, `MonitorEvaluator` |
| `ask/orchestrator.py` | 6-role ASK runtime orchestrator + 7 tools + Auto mode | `ASKOrchestrator`, `compute_lead_score` |
| `ask/integrations.py` | Section 7 disabled-by-default integration catalog & real health checks | `IntegrationService`, `BUILTIN_INTEGRATION_CATALOG` |
| `ask/plugins.py` | `agroverse.plugin.v1` manifests, isolated subprocess runner & rollback | `IsolatedPluginRunner`, `PluginLifecycleManager`, `BUILTIN_READONLY_PLUGIN_MANIFEST` |
| `ask/mcp_server.py` | Outbound MCP server exposing 8 tenant-authorized tools (flag OFF by default) | `ASKMCPServer`, `MCP_EXPOSED_TOOLS`, `build_fastmcp_server` |
| `ask/mcp_client.py` | Inbound MCP client for Streamable HTTP & allowlisted stdio (flag OFF by default) | `ASKMCPClient` |

---

## 2. Local-First ASK Runtime & Empirical Ollama Benchmark (2026-12-08)

Core marketplace flows and ASK local research **operate with zero external API keys**.

### Measured Host Hardware & Local Ollama Verification
- **Host RAM:** 7.82 GB total (`C:` 136.74 GB free, `D:` 821.42 GB free)
- **Ollama endpoint:** `http://127.0.0.1:11434` (`C:\Users\shand\AppData\Local\Programs\Ollama\ollama.exe`)
- **Measured models:**
  - `llama3.2:3b` (Q4_K_M, 2.57 GB RAM footprint, CPU runner): **PASS** on `/api/chat` native `tool_calls` (`37.15s`, HTTP 200) **and** structured JSON schema (`7.02s`, HTTP 200). Selected as `DEFAULT_ASK_OLLAMA_MODEL`.
  - `qwen3:4b` (Q4_K_M, 3.19 GB RAM footprint, CPU runner): **PASS** on structured JSON (`9.19s`, HTTP 200, `think=false`), while `/api/chat` `tools` emitted `tool_calls: null` at `73.32s` and timed out at `120s` under CPU memory constraints. Kept selectable in the local model catalog.
  - `nomic-embed-text:latest` (274 MB) & `llama3.2:1b` (1.32 GB) also installed locally.
- **Zero-Key Fallback:** When Ollama is disabled or unreachable, `DeterministicASKPlanner` parses English, Hindi (Devanagari), and Hinglish agricultural requests, maps HS codes, runs curated Section 5.7 sources, and executes bounded discovery cleanly (`degraded=true`, `provider_used="deterministic"`).

---

## 3. Authorized Trade Data Adapters, Section 5.7 Registry & Provenance

- **Aggregate Trade Statistics (`APEDA`, `DGFT`, `UN Comtrade`, `FAOSTAT`, `ITC Trade Map`, `AGMARKNET`, `e-NAM`, `data.gov.in`):** `provides_contact_data = False`. Aggregate country/HS volumes are never converted into fictional company leads or shipments.
- **Official Verification Registries (`DGFT IEC`, `GST`, `MCA`, `APEDA e-RCMC`, `FSSAI FoSCoS`, `UK Companies House`, `EU VIES`):** Credentialed/CAPTCHA-protected portals return `status="restricted_manual"` with the official portal URL and manual review guidance unless an approved official API is explicitly configured. DGFT/APEDA registry credentials are intentionally separate from aggregate-flow credentials: `DGFT_REGISTRY_API_BASE_URL`, `DGFT_REGISTRY_API_PATH`, `DGFT_REGISTRY_API_KEY` and their `APEDA_` equivalents. Other approved authority/partner endpoints may use `REGISTRY_API_BASE_URL`, `REGISTRY_API_PATH`, and `REGISTRY_API_KEY`; the adapter passes `registry_type` and `country_code`. A configured endpoint must explicitly return a valid/invalid result; HTTP 200 alone never becomes `verified`.
- **Fetch & Extraction (`FetchProvider`):** Enforces 10-URL batch cap, SSRF IP/hostname/redirect blocklist (`app.security.ask_guards`), 5 MiB byte cap, `trafilatura`/`beautifulsoup4`/`lxml`/`pypdf` extraction, and `<untrusted_external_data>` prompt-injection fencing.
- **Dataset Export (`DatasetRunner`):** Enforces canonical company deduplication, per-cell provenance (`source_url`, `retrieved_at`), explicit `null_reasons`, and CSV/XLSX formula-injection neutralization (`'`).

---

## 4. Section 7 Optional Integrations, Plugins & Bidirectional MCP

All optional external integrations default **OFF**:
```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.2:3b
SEARXNG_BASE_URL=
ASK_OPTIONAL_INTEGRATIONS_ENABLED=false
ASK_MCP_CLIENT_ENABLED=false
ASK_MCP_SERVER_ENABLED=false
```

### `agroverse.plugin.v1` Manifest Format & Isolation
- Built-in example: `ag-source-apeda-local` (`MIT`, read-only `["search", "fetch"]`, `write_permissions=[]`, SHA-256 checksum verified).
- `IsolatedPluginRunner` executes local scripts via `python -I` inside an allowlisted directory with all parent secrets stripped from `env`, `10s` timeout, `256 KiB` stdout cap, and untrusted-output wrapping.
- `PluginLifecycleManager` supports staged install -> health-check activation -> last-known-good rollback.

### Bidirectional MCP (`mcp==2.3.0`, MIT)
- **Outbound (`ASKMCPServer` / `build_fastmcp_server`):** Exposes 8 tenant-authorized tools (`ask_search`, `ask_fetch`, `ask_research`, `ask_find_buyers`, `ask_find_suppliers`, `ask_verify_company`, `ask_get_job`, `ask_export_dataset`), enforcing `org_id` isolation and zero secret/admin exposure.
- **Inbound (`ASKMCPClient`):** Supports remote Streamable HTTP (`https://` + SSRF check) and allowlisted local stdio (`python`/`node`/`npx`/`uvx` only, stripped `env`), enforcing per-tool grants, explicit confirmation for write tools, and untrusted output wrapping.

---

## 5. Mounting into FastAPI (`@backend` Integration Hook)

- Legacy/V1 router (`backend/app/main.py`): `create_trade_ai_router(TradeAIDependencies(...))` at `/api/v1/trade-ai` + `matching_service.match_for_rfq(rfq, candidates)`.
- ASK V2.5 & Section 7 packages (`app.trade_ai.ask`): import `ASKOrchestrator`, `SearchProvider`, `FetchProvider`, `RegistryProvider`, `DatasetRunner`, `MonitorEvaluator`, `OllamaChatClient`, `IntegrationService`, `PluginLifecycleManager`, `ASKMCPServer`, `ASKMCPClient`.

---

## 6. Official aggregate-data sync (Problem 5)

The live path is now explicit and auditable:

1. `UN_COMTRADE_PUBLIC_PREVIEW_ENABLED=true` enables the official no-key preview. A subscription key can be supplied for the full API through `UN_COMTRADE_SUBSCRIPTION_KEY`. ISO country inputs are normalized to current UN Comtrade reporter/partner codes (for example, India `IN` -> `699`).
2. `FAOSTAT_LIVE_ENABLED=true` enables the documented production API base in `FAOSTAT_API_BASE_URL`; the trade domain defaults to `TM`.
3. APEDA and DGFT stay `not_configured` until an authorized operator provides the approved endpoint path, base URL, and credential. The code does not invent a public `/trade-flows` or `/exim` endpoint.
4. `persist_aggregate_flows` writes only aggregate flows to `trade_observations`. Each row stores `source_id`, `source_name`, `source_url`, `dataset_id`, retrieval timestamp, HS code, reporter/partner country, unit, license name/terms, and `is_demo`.
5. The opt-in directory remains a separate adapter and table path; aggregate statistics are never used as buyer contacts.

Run a scheduled sync from `backend`:

```text
python -m scripts.sync_trade_data --source all --hs-code 100630 --reporter IN --partner AE --year 2025
```

Use Windows Task Scheduler or cron to invoke that command on the desired cadence. It exits `2` when every requested source is unconfigured, `1` on provider errors, and `0` when at least one source completes successfully. Use `--dry-run` to verify provider responses without writing rows.

## 7. Document knowledge and memory

- ASK accepts PDF, DOCX, CSV, XLSX and TXT uploads. Indexing completes before the upload returns ready. Extraction failures return an error and do not create a ready document.
- Retrieval is restricted to attached documents in the caller's organization. PostgreSQL ranks bounded keyword candidates and exact pgvector cosine candidates. Vectors are used only when their saved provider/model fingerprint matches the current configuration. Legacy documents can be reindexed from the library.
- Configure a 768-dimensional local Ollama embedding model with `ASK_EMBEDDING_PROVIDER=ollama`, `ASK_EMBEDDING_BASE_URL` and `ASK_EMBEDDING_MODEL`. The default is keyword-only. A configured embedding failure during upload returns an error. Query-time failures fall back to keyword search with a visible limitation.
- OpenAI-compatible embeddings and cloud generation require `ASK_ALLOW_PAID_PROVIDERS=true`. Cloud ASK also requires the existing integration flag and an explicit non-local policy. Leave these disabled without authorization. Credentials remain server-side.
- Memory contains only entries explicitly saved by the user. The preference switch controls use of saved entries for that user and organization. Disabling memory preserves entries for review or deletion. ASK conversations and job results are private to their creator. Existing conversation messages and explicitly saved reports can retain previously generated text after a document or memory is deleted.
- The uploading user or an organization admin can delete a document. Deletion removes its searchable chunks and private file. Existing citations to it no longer open.
