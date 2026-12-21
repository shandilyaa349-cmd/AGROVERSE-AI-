# AGROVERSE AI — V2.5 ASK & Extensible Integrations Architecture Contract

**Version:** 2.5 Extension Contract | **Date:** 2026-12-09 | **Owner:** Role 1 (Research & Product)
**Consumers:** `@backend`, `@trade-ai`, `@frontend`, `@security`, `@qa`  
**Superseding Baseline:** `AGROVERSE_AI_FINAL_FREEZE_REPORT_V2_5_EXTENSIBLE_ASK.md` (Sections 0, 0A, 5, 6, 7)

---

## 1. Non-Negotiable Principles & Compatibility Rules

1. **Strict UI/UX Freeze (Section 0):**
   - Existing marketplace routes, warm light theme tokens (`#f7f6f1`, `#fffefa`, `#254b35`, `#c18328`), navigation, and component geometry are frozen.
   - ASK lives on **one persistent route: `/ask`** inside the existing website shell (plus one existing-style nav link if absent), with tabs/drawers for History, Schema, Sources, Monitors, Datasets, Vault, Browser Profiles, and Integrations/Plugins.
2. **Local-First Zero-Key Default (Section 0A & 6):**
   - Core marketplace and ASK local tools (`Search`, `Fetch`, `Browser`, `Agent`, `Monitor`, `Research`, `Datasets`) MUST operate with **zero external API keys**.
   - Default local runtime: Ollama (`OLLAMA_BASE_URL=http://127.0.0.1:11434`, Qwen/Llama tested local model) + deterministic planner/parser fallback + local HTTP (`httpx` + `trafilatura`/`beautifulsoup4`) + optional private SearXNG JSON + local Playwright Chromium.
   - Optional external integrations/MCP/cloud providers are **disabled by default** (`ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`, `ASK_MCP_CLIENT_ENABLED=false`, `ASK_MCP_SERVER_ENABLED=false`).
3. **Backward Compatibility with Existing `/api/v1`:**
   - Existing JWT (`iss="agroverse-auth"`, `aud="agroverse-api"`), RBAC (`buyer`, `supplier`, `moderator`, `admin`), PostgreSQL RLS (`app.current_org_id`, `app.current_role`), and `/api/v1/*` endpoints remain untouched.
   - All new ASK tables and columns are **additive** via Alembic migration (`down_revision = '5cc4a50a2e44'`).

---

## 2. Six Runtime Research Roles & Seven ASK Tools + Auto Mode

### A. Six Runtime Research Roles (Logical Workflow Steps)
1. **Orchestrator / Planner:** Parses natural-language goal (English, Hindi, Hinglish), extracts HS/country/commodity/budget constraints, selects tools in `Auto` mode, enforces stopping rules & caps.
2. **Buyer Intelligence:** Discovers importers, distributors, wholesalers, processors, retailers, and documented open RFQs; distinguishes `active_buyer` (dated open requirement) from `potential_buyer` (historic imports/category fit).
3. **Supplier Intelligence:** Discovers farmers, FPOs, mandis, mills, warehouses, producers, and exporters with origin, MOQ, capacity, and certifications when evidenced.
4. **Browser / Extraction:** Permitted navigation, structured extraction, pagination, document parsing (`PDF`/`CSV`/`XLSX`/`HTML`), bounded concurrency, and per-field evidence capture.
5. **Government / Contact / Trade Verification:** Cross-checks legal registries (DGFT IEC, GSTIN, MCA, APEDA RCMC, FSSAI, UK Companies House, EU VIES), public business contacts, and trade observations; marks conflicting or restricted/CAPTCHA-gated portals explicitly rather than inventing records.
6. **Matching / Reporting / Outreach:** Scores and explains lead matches (separating identity, product relevance, contact availability, documented activity, freshness), saves private datasets, drafts outreach emails requiring explicit human approval, and publishes selected records only via moderation/approval.

### B. Seven ASK Tools + `Auto` Mode
| Mode / Tool | Required Inputs | Output & Acceptance |
|---|---|---|
| `auto` (default) | `goal`, optional `depth` (`quick|standard|deep`), `filters` (`country`, `category`, `hs_code`), `max_records`, `budget` | Planner selects minimal necessary tools (`Search -> Fetch` for simple lookups; `Browser` only if permitted & needed; `Research` for multi-source synthesis; `Datasets` for structured tables; `Monitor` for recurring watches). |
| `agent` | `goal`, optional `output_schema`, `vault_secret_refs[]`, `browser_profile_id` | Multi-step tool execution with persisted `agent_events`, bounded iterations, cancel/retry, and source-cited structured result. |
| `search` | `query`, `allowed_domains[]`, `blocked_domains[]`, `country`, `language`, `limit` | Ranked results (`title`, `url`, `snippet`, `retrieved_at`, `source_provider`) via private SearXNG JSON and/or curated public agriculture source adapters. |
| `fetch` | `urls[]` (max batch cap `10`), `format` (`markdown|text|structured`), `cache_preference`, `include_selectors[]`, `exclude_selectors[]`, `extract_links`, `extract_metadata` | Per-URL extraction result, HTTP status, timestamps, links/metadata, and SSRF-safe error reporting. |
| `browser` | `start_url` (validated HTTP/HTTPS, SSRF-blocked), `timeout_minutes` (`5|15|30|60`), `profile_id?`, `actions[]` | Isolated Playwright Chromium session, navigation timeline, permitted PNG preview endpoint (NO raw CDP URLs or cookies leaked to frontend), automatic inactivity teardown, manual stop. |
| `monitor` | `name`, `target_url_or_topic`, `condition_prompt`, `cadence_cron_or_minutes`, `expires_at?`, `notify_on_change` | Persistent `monitor_rules` + `monitor_runs`, normalized content snapshots/diffs, deduplicated change notifications, pause/resume/delete. |
| `research` | `goal`, `depth` (`quick|standard|deep`), `include_sites[]`, `exclude_sites[]`, `country`, `commodity`, `budget` | Multi-source cited report, coverage & limitations section, conflict handling, `discovered_companies` + `evidence_observations` (strictly no synthetic leads). |
| `datasets` | `goal_or_prompt`, `schema_fields[]`, `target_count`, `filters`, `concurrency_cap`, `cost_cap` | Persisted `dataset_definitions` + `dataset_rows` with per-cell evidence URL, deduplication, partial results on cap, CSV/XLSX/JSON export (formula-injection escaped), and optional approval-gated marketplace import. |

---

## 3. Additive PostgreSQL Data Model (Extending `5cc4a50a2e44`)

All new tables use `UUID` PKs, `TIMESTAMPTZ` UTC timestamps, `organization_id` tenant foreign keys, indexes, and `FORCE ROW LEVEL SECURITY` (`app.current_org_id`, `app.current_role`).

### A. Existing Table Additive Extensions
- **`research_jobs`** (existing in `backend/app/models/intelligence.py`):
  - Add nullable columns: `conversation_id` (FK `ask_conversations.id`), `mode` (`auto|agent|search|fetch|browser|monitor|research|datasets`), `depth` (`quick|standard|deep`), `budget_json` (JSONB), `usage_summary_json` (JSONB), `cancel_requested` (bool, default `false`), `idempotency_key` (varchar nullable), `started_at`, `updated_at`.
  - Widen `ck_research_job_type` to allow existing values (`buyer_discovery`, `supplier_discovery`, `trade_flow_sync`, `rfq_matching`) PLUS ASK modes (`ask_auto`, `ask_agent`, `ask_search`, `ask_fetch`, `ask_browser`, `ask_monitor`, `ask_research`, `ask_datasets`).
  - Widen `ck_research_job_status` to allow `queued`, `running`, `completed`, `failed`, `cancelled`, `partial`.

### B. New ASK Workspace & Evidence Tables (21 Tables)
1. **`ask_conversations`**: `id`, `organization_id`, `user_id`, `title`, `default_mode`, `default_depth`, `language_hint`, `context_json` (JSONB), `created_at`, `updated_at`.
2. **`ask_messages`**: `id`, `conversation_id` (FK), `organization_id`, `role` (`user|assistant|system|tool`), `content`, `attachments_json` (JSONB), `citations_json` (JSONB), `job_id` (nullable FK `research_jobs`), `created_at`.
3. **`research_tasks`**: `id`, `job_id` (FK `research_jobs`), `organization_id`, `role_name` (6 runtime roles), `tool_name`, `status` (`queued|running|completed|failed|cancelled`), `input_json`, `output_json`, `error_message`, `started_at`, `completed_at`.
4. **`agent_events`**: `id`, `job_id` (FK `research_jobs`), `organization_id`, `seq` (int, per-job monotonic for SSE `id:` resume), `event_type` (`plan|tool_start|tool_result|evidence|warning|budget|completed|failed|cancelled`), `payload_json`, `created_at`.
5. **`research_sources`**: `id`, `organization_id` (nullable for global official sources), `source_key`, `name`, `category` (`official_trade|official_registry|directory|search|custom`), `base_url`, `access_mode`, `license_terms`, `is_enabled`, `metadata_json`, `last_checked_at`.
6. **`discovered_companies`**: `id`, `organization_id`, `job_id` (nullable FK), `legal_name`, `trading_name`, `website`, `address`, `city`, `state_region`, `country_code`, `company_type` (`buyer|supplier|both`), `buyer_activity_status` (`potential|active|unknown`), `categories_json`, `hs_codes_json`, `origin_countries_json`, `destination_countries_json`, `moq_summary`, `capacity_summary`, `price_summary`, `verification_state` (`discovered|evidence_supported|partially_verified|registry_verified|needs_review|rejected|stale`), `approval_status` (`private_research|pending_review|approved|rejected`), `published_company_id` (nullable FK `companies.id`), `created_at`, `updated_at`. (Unique/dedupe index on `(organization_id, lower(legal_name), country_code)`).
7. **`evidence_observations`**: `id`, `organization_id`, `discovered_company_id` (nullable FK), `job_id` (nullable FK), `field_name`, `field_value`, `source_url`, `source_type`, `provider_name`, `excerpt`, `record_period`, `verification_status`, `confidence_reason`, `limitations`, `is_conflicting` (bool), `retrieved_at`, `created_at`.
8. **`contact_observations`**: `id`, `organization_id`, `discovered_company_id` (FK), `contact_type` (`email|phone|whatsapp|contact_page|social`), `normalized_value`, `label` (`general|sales|purchase|support`), `syntax_valid` (bool), `mx_checked` (bool nullable — explicitly NOT ownership proof), `is_published_official` (bool), `source_url`, `retrieved_at`, `opt_out_status` (`active|opted_out`), `created_at`.
9. **`registry_checks`**: `id`, `organization_id`, `discovered_company_id` (nullable FK), `company_id` (nullable FK `companies`), `registry_type` (`IEC|GSTIN|CIN_LLPIN|APEDA_RCMC|FSSAI|UK_COMPANIES_HOUSE|EU_VIES|OTHER`), `jurisdiction`, `identifier_masked`, `status` (`verified|not_found|restricted_manual|pending|error|stale`), `source_url`, `limitations`, `checked_at`, `raw_summary_json`.
10. **`lead_scores`**: `id`, `organization_id`, `discovered_company_id` (FK), `identity_score` (numeric), `product_relevance_score`, `contact_availability_score`, `activity_score`, `freshness_score`, `overall_score`, `weights_json`, `explanation`, `computed_at`.
11. **`company_matches`**: `id`, `organization_id`, `rfq_id` (nullable FK `rfqs`), `source_company_id` (nullable), `discovered_company_id` (nullable), `match_score`, `reasons_json`, `limitations`, `created_at`.
12. **`browser_sessions`**: `id`, `organization_id`, `user_id`, `profile_id` (nullable FK `browser_profile_metadata`), `status` (`starting|active|paused|stopped|expired|failed`), `start_url`, `current_url`, `timeout_minutes`, `last_screenshot_file_id` (nullable FK `stored_files`), `expires_at`, `created_at`, `closed_at`.
13. **`browser_profile_metadata`**: `id`, `organization_id`, `user_id`, `name`, `domain_scope`, `encrypted_state_ref` (server-side encrypted ref, NEVER exposed to client), `consent_confirmed` (bool), `status` (`active|revoked|expired`), `expires_at`, `created_at`.
14. **`dataset_definitions`**: `id`, `organization_id`, `user_id`, `conversation_id` (nullable FK), `name`, `prompt`, `schema_json` (JSONB column definitions), `filters_json`, `target_count`, `status` (`draft|running|partial|completed|failed`), `created_at`, `updated_at`.
15. **`dataset_rows`**: `id`, `dataset_id` (FK `dataset_definitions`), `organization_id`, `discovered_company_id` (nullable FK), `row_data_json` (JSONB), `cell_provenance_json` (JSONB mapping `column -> {source_url, retrieved_at, status}`), `dedupe_key`, `approval_status` (`private|approved_for_marketplace|rejected`), `created_at`.
16. **`monitor_rules`**: `id`, `organization_id`, `user_id`, `name`, `target_type` (`url|topic|rfq_watch`), `target_value`, `condition_prompt`, `cadence_minutes`, `status` (`active|paused|expired|deleted`), `notify_in_app` (bool), `last_snapshot_hash`, `last_run_at`, `next_run_at`, `expires_at`, `created_at`.
17. **`monitor_runs`**: `id`, `rule_id` (FK `monitor_rules`), `organization_id`, `status` (`unchanged|changed|failed`), `diff_summary`, `snapshot_excerpt`, `alert_dedupe_key`, `notification_created` (bool), `ran_at`.
18. **`provider_config_metadata`**: `id`, `organization_id` (nullable for system-wide), `provider_key`, `provider_kind` (`model|search|fetch|browser|registry|trade|email`), `display_name`, `is_enabled` (bool, default `false` for external), `config_json` (non-secret settings ONLY), `health_status` (`connected|not_configured|disabled|degraded|failed|unsupported`), `last_checked_at`, `updated_at`.
19. **`usage_records`**: `id`, `organization_id`, `user_id`, `job_id` (nullable FK), `provider_key`, `metric_type` (`llm_tokens|search_calls|fetch_urls|browser_minutes|dataset_rows|mcp_calls`), `quantity` (numeric), `estimated_cost_usd` (numeric), `is_estimated` (bool, default `true`), `created_at`.
20. **`approval_events`**: `id`, `organization_id`, `actor_user_id`, `action_type` (`outreach_send|publish_company|dataset_import|integration_enable|browser_auth_session|mcp_write_tool`), `target_type`, `target_id`, `decision` (`approved|rejected`), `notes`, `created_at`.

### C. Section 7 Optional Integrations, Plugins & MCP Tables (8 Tables)
1. **`integration_catalog`**: `id`, `slug` (unique), `name`, `publisher`, `semver`, `license_spdx`, `integration_type` (`local_model|cloud_model|mcp_remote|mcp_stdio|plugin_manifest|business_connector`), `capabilities_json`, `config_schema_json`, `required_scopes_json`, `network_allowlist_json`, `write_permissions_json`, `checksum_sha256`, `is_builtin`, `created_at`.
2. **`integration_instances`**: `id`, `organization_id`, `catalog_id` (FK `integration_catalog`), `display_name`, `status` (`not_installed|not_configured|disabled|connected|degraded|failed|update_available|unsupported`), `is_enabled` (bool, default `false`), `active_version`, `config_json` (non-secret), `consent_scopes_json`, `last_health_at`, `last_error`, `created_at`, `updated_at`.
3. **`integration_grants`**: `id`, `instance_id` (FK `integration_instances`), `organization_id`, `granted_by_user_id`, `allowed_tools_json`, `allowed_data_destinations_json`, `budget_caps_json`, `revoked_at`, `created_at`.
4. **`integration_credentials`**: `id`, `instance_id` (FK `integration_instances`), `organization_id`, `credential_ref_name`, `encrypted_payload` (Fernet/AES-GCM server-side encrypted; NEVER plaintext or returned in API), `key_version`, `scopes_json`, `expires_at`, `rotated_at`, `created_at`.
5. **`integration_tool_registry`**: `id`, `instance_id` (FK `integration_instances`), `organization_id`, `namespaced_tool_name`, `description`, `input_schema_json`, `is_read_only` (bool), `requires_confirmation` (bool, default `true` if write), `is_enabled` (bool), `discovered_at`.
6. **`integration_health_events`**: `id`, `instance_id` (FK `integration_instances`), `organization_id`, `status`, `latency_ms`, `message`, `checked_at`.
7. **`integration_usage`**: `id`, `instance_id` (FK `integration_instances`), `organization_id`, `tool_name`, `status` (`ok|error|denied|timeout`), `duration_ms`, `tokens_or_units`, `created_at`.
8. **`integration_versions`**: `id`, `instance_id` (FK `integration_instances`), `semver`, `manifest_json`, `config_snapshot_json`, `is_last_known_good` (bool), `installed_at`.

---

## 4. REST + SSE API Contract (`/api/ask/*` & `/api/v1/integrations/*`)

All endpoints require Bearer JWT (`buyer`, `supplier`, `moderator`, `admin`), enforce tenant RLS + explicit `organization_id` checks, rate limits, and SSRF validation.

### A. ASK Workspace Endpoints (`/api/ask`)
- **Conversations:**
  - `GET /api/ask/conversations` -> list tenant/user conversations
  - `POST /api/ask/conversations` -> `{title?, default_mode?, default_depth?}` -> `201`
  - `GET /api/ask/conversations/{id}/messages` -> chronological messages + citations
  - `POST /api/ask/conversations/{id}/messages` -> `{content, mode?: "auto"|..., depth?: "quick"|"standard"|"deep", filters?, attachments?, max_records?, budget?}` -> creates message + launches `research_jobs` record (`201` `{message, job}`)
  - `DELETE /api/ask/conversations/{id}` -> deletes user/tenant chat context
- **Jobs & Live SSE Progress:**
  - `GET /api/ask/jobs` -> list org research jobs
  - `POST /api/ask/jobs` -> direct job launch `{conversation_id?, mode, goal, input_params, budget?}` (supports `Idempotency-Key` header)
  - `GET /api/ask/jobs/{id}` -> job status, tasks, usage summary, provider used
  - `GET /api/ask/jobs/{id}/events` -> **`text/event-stream`** SSE stream emitting `id: <seq>\nevent: <event_type>\ndata: <json>\n\n`; supports `Last-Event-ID` / `?since_seq=` reconnect replay
  - `POST /api/ask/jobs/{id}/cancel` -> cancels running job cleanly
  - `POST /api/ask/jobs/{id}/retry` -> retries failed/cancelled job
  - `GET /api/ask/jobs/{id}/results` -> structured findings, `discovered_companies`, `evidence_observations`, limitations
- **Browser Sessions (Permitted Preview & Manual Control):**
  - `POST /api/ask/browser/sessions` -> `{start_url, timeout_minutes?: 15, profile_id?}` (SSRF-checked)
  - `GET /api/ask/browser/sessions/{id}` -> status, current URL, expiry, screenshot URL (`/api/v1/files/download/{token}` or `/api/ask/browser/sessions/{id}/screenshot`)
  - `POST /api/ask/browser/sessions/{id}/action` -> `{action: "navigate"|"click"|"scroll"|"extract", url?, selector?}`
  - `POST /api/ask/browser/sessions/{id}/stop` -> closes Chromium context cleanly
- **Monitors:**
  - `GET /api/ask/monitors`, `POST /api/ask/monitors`, `PATCH /api/ask/monitors/{id}`, `DELETE /api/ask/monitors/{id}`
  - `POST /api/ask/monitors/{id}/run` -> triggers immediate check
  - `GET /api/ask/monitors/{id}/runs` -> diff history
- **Datasets & Review/Publish:**
  - `GET /api/ask/datasets`, `POST /api/ask/datasets`, `GET /api/ask/datasets/{id}`, `DELETE /api/ask/datasets/{id}`
  - `GET /api/ask/datasets/{id}/export?format=csv|xlsx|json` -> safe formula-escaped export with per-field source URLs and null reasons
  - `POST /api/ask/datasets/{id}/rows/{row_id}/approve` -> submits selected lead for admin/moderation review or publishes approved fields (never auto-publishes unverified private leads)
- **Vault & Browser Profiles (Private Encrypted Refs Only):**
  - `GET /api/ask/vault`, `POST /api/ask/vault`, `DELETE /api/ask/vault/{id}` (never returns raw secret values)
  - `GET /api/ask/browser/profiles`, `POST /api/ask/browser/profiles`, `DELETE /api/ask/browser/profiles/{id}`
- **Runtime Provider Status:**
  - `GET /api/ask/providers/status` -> reports real local Ollama models (`GET /api/tags`), SearXNG availability, Playwright Chromium availability, and configured optional providers (`connected` vs `not_configured` vs `disabled` — never fake connected).

### B. Section 7 Integrations, Plugins & MCP Endpoints (`/api/v1/integrations`)
Admin/authorized-user scoped (`401`/`403` for anonymous or unauthorized roles; public visitors cannot read/write connectors):
- `GET /api/v1/integrations/catalog` -> curated + custom plugin manifest catalog
- `POST /api/v1/integrations/catalog/import` -> import & schema-validate plugin manifest JSON (no arbitrary code import)
- `GET /api/v1/integrations` -> tenant `integration_instances` with state, version, health
- `POST /api/v1/integrations/{slug}/install` -> creates instance + version snapshot
- `POST /api/v1/integrations/{id}/configure` -> stores non-secret config + server-side encrypted credential ref
- `POST /api/v1/integrations/{id}/test` -> executes real health/capability test (`ollama`, `mcp`, `provider`) & records `integration_health_events`
- `POST /api/v1/integrations/{id}/enable` / `disable` / `rollback` / `uninstall`
- `GET /api/v1/integrations/{id}/tools` -> discovered tools & per-tool confirmation policies
- `GET /api/v1/integrations/{id}/usage` -> usage ledger

---

### Conversation workspace

The ASK workspace stores conversations and messages through the existing tenant-scoped APIs. `GET /api/ask/conversations?q=...` searches titles and message content within the caller's organization. Follow-up jobs receive a bounded excerpt of earlier turns from that conversation. Clear references can inherit the previous commodity and destination when the new question omits a commodity.

Leased workers publish intermediate execution events in short transactions. The final event and answer are committed with the job result. The workspace replays persisted events and polls job status after the finite SSE response closes, including after a refresh. Validation appears only when the worker reports that phase. Retried jobs may retain earlier events, so the client checks current status before treating a replayed terminal event as final.

Uploaded-document citation numbers refer to the exact retrieved chunk labels. Reports use the existing authenticated PDF endpoint. Saved research in the sidebar lists existing datasets. External actions remain subject to the existing approval controls.

## 5. Plugin Manifest Schema & Bidirectional MCP Contracts

### A. Plugin Manifest Schema (`agroverse.plugin.v1`)
```json
{
  "schema_version": "agroverse.plugin.v1",
  "id": "ag-source-apeda-local",
  "publisher": "agroverse-core",
  "semver": "1.0.0",
  "description": "Read-only local APEDA AgriExchange CSV/metadata source adapter",
  "license": "MIT",
  "integration_type": "plugin_manifest",
  "capabilities": ["search", "fetch"],
  "config_schema": {"type": "object", "properties": {"cache_ttl_seconds": {"type": "integer", "default": 3600}}},
  "required_auth_scopes": ["read:trade_sources"],
  "network_allowlist": ["apeda.gov.in", "agriexchange.apeda.gov.in"],
  "write_permissions": [],
  "min_agroverse_version": "1.0.0",
  "checksum_sha256": "<sha256-hex>"
}
```
- **Security Rules:** Custom stdio executables MUST be on an explicit admin binary allowlist (no arbitrary shell strings or env inheritance); remote MCP URLs MUST pass HTTPS + SSRF private/metadata IP blocklists; plugin outputs are tagged untrusted data.

### B. Outbound MCP Server Contract (`/mcp` or stdio server, gated by `ASK_MCP_SERVER_ENABLED`)
Exposes 8 narrow, tenant/token-authorized read/research tools (no raw SQL/admin/secret access):
1. `ask_search(query, country?, hs_code?, limit?)`
2. `ask_fetch(urls[], format?)`
3. `ask_research(goal, depth?, country?, commodity?)`
4. `ask_find_buyers(commodity, target_country, hs_code?, max_records?)`
5. `ask_find_suppliers(commodity, origin_country, hs_code?, max_records?)`
6. `ask_verify_company(company_name, country_code, registration_id?, registry_type?)`
7. `ask_get_job(job_id)`
8. `ask_export_dataset(dataset_id, format)` (respects tenant ownership & CSV sanitization)

### Trade compliance questions

ASK identifies export/import document and policy questions from the existing
commodity and trade-lane parser. With public web research explicitly enabled,
it limits compliance searches to APEDA, DGFT and CBIC domains, plus UAE MOCCAE
and Dubai Customs for UAE destinations. It cites only successfully fetched
official pages, shows source publication dates when supplied and retrieval
dates, and flags older or undated statements. The checklist is for manual
confirmation: an official page excerpt alone does not establish that a rule
applies to a specific HS line, shipment or entry point. Missing duty rates,
certificates and destination requirements remain unverified. Free-form AI
synthesis is disabled for this path so a configured model cannot fill gaps
with unsupported compliance claims. TinyFish and public search remain subject
to existing consent, provider settings and budgets.
