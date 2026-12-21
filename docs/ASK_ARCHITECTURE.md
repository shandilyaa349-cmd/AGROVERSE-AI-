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
# Public company discovery and TinyFish

ASK uses the existing provider router for Gemini, Groq, NVIDIA, OpenRouter and
Ollama. Configure model credentials in Settings → AI Providers. The answer
model and web retrieval are separate permissions. Local Only blocks web
retrieval. In ASK Settings select Auto (Local Default + Cloud Fallback) and
explicitly enable public web retrieval for the session to permit it. The
model selector still controls model destinations and cloud consent separately.

For TinyFish, set the following in the server's local environment or ignored
local `.env` file. Keep the key out of the frontend and Git.

```dotenv
ASK_OPTIONAL_INTEGRATIONS_ENABLED=true
ASK_PUBLIC_WEB_ENABLED=true
ASK_ALLOW_PAID_PROVIDERS=true
TINYFISH_ENABLED=true
TINYFISH_MODE=primary
TINYFISH_API_KEY=
```

The paid-provider flag permits potentially billable requests. Leave it false
unless the operator authorizes the cost. `fallback` uses TinyFish after the
configured private search service. Restart the API and research worker after
changing settings. The settings drawer can run one explicitly confirmed public
search test as an admin. A configured key alone does not establish a connection.
The test consumes a research allowance and may incur provider usage.
Remote TinyResearch is a separate operation. It requires explicit
`tinyfish_research_consent`, `web_consent` and a `tinyfish_research_mode` of
`deep` or `max` in the authorized request. It sends the full research goal
to TinyFish and may incur charges. Ordinary searches never start it.

Search only sends recognized commodity terms, role and country to TinyFish.
Directory results are reference links. Discovery avoids fetching the listed
directories, and searches for same-host contact pages within the URL budget.
Business-role email addresses must match the page hostname. Phone and
WhatsApp values require a nearby explicit label. These observations do not
establish ownership, deliverability, consent or current buying demand.
Results require human review. Saving to a shortlist does not send outreach.
An absent source, contact or country remains unconfirmed.

## Directory access review

Reviewed 2026-12-21. Terms may change. The registry in
`backend/app/trade_ai/ask/sourcing_sources.py` is reference-only. Obtain
permission or an appropriately licensed API before automated directory use.

| Source | Access guidance |
| --- | --- |
| [APEDA](https://apeda.gov.in/exporter-directory) | Public directory. [Copyright policy](https://apeda.gov.in/sites/default/files/documents/2024-07/Copyright_Policy.pdf) requires permission for reproduction. |
| [FIEO](https://fieo.org/ViewExporters.php) | Public directory. Automated reuse permission remains unconfirmed. |
| [IndiaMART](https://www.indiamart.com/terms-of-use.html) | Systematic retrieval requires written permission. |
| [TradeIndia](https://www.tradeindia.com/about-us/terms/terms_01.html) | Automated downloading requires written consent. |
| [Alibaba](https://cdn.contract.alibaba.com/terms/b_platform_service_agreement/20260629111612931/20260629111612931.html?lng=en) | Systematic retrieval requires permission. |
| [Global Sources](https://s.globalsources.com/SITE/TERMSOFUSE.HTM) | Reuse is restricted. Review licensing before automation. |
| [Kompass](https://gb.kompass.com/l/terms-of-use) | Database use is subject to licence and scope restrictions. |
| [TradeKey](https://www.tradekey.com/) | Applicable terms could not be confirmed. Obtain permission before automation. |
| [go4WorldBusiness](https://www.go4worldbusiness.com/terms) | Systematic retrieval and compilation are prohibited. |
| [Dubai Chambers](https://www.dubaichambers.com/en/terms-and-conditions/) | Restricted areas and reproduction require authorization. |

See [TinyFish Search documentation](https://docs.tinyfish.ai/tinysearch/reference)
for authentication and error codes. Live service availability and quotas
require an authorized connection test.

### Licensed directory discovery

Directory discovery is off by default. After obtaining permission for the
specific use, an operator may set `ASK_DIRECTORY_SEARCH_ALLOWED_DOMAINS` to
comma-separated exact domains from the registry above. The setting does not
grant a licence. No directory pages are fetched. ASK uses indexed titles as
search hints, looks up at most three candidate company websites through
TinyFish, and requires matching identity and fetched commodity/country evidence.
Directory links remain unverified references and directory contact snippets
are discarded. Different published values for the same contact purpose across
pages are flagged for review. Multiple office numbers can be legitimate.

Buyer Finder and ASK lead results offer Google Maps search links built from
the recorded company name and location. Buyer Finder also offers a separate
Maps search for the entered commodity, business type, city and country. These
links open Maps in the user's browser. Maps listings are not imported, cached,
or treated as evidence of buying activity or published contact information.
Contact links and evidence continue to come from separately fetched public
company pages. A Maps search can return several businesses with similar names,
so users should confirm the listing before relying on it.

Public company research follows same-host Contact, About, Sales and Export
links discovered on a fetched company page, within the existing URL and time
budget. Contact pages are prioritized when the budget cannot cover every link.
Local public-page fetches use at most three concurrent workers, preserve result
order, and retain the existing per-URL timeout and network validation. The ASK
answer includes one seven-column lead table with cited contacts, a source and
matching reason, and an explicit last-checked date. A requested count is an
upper bound; the configured URL and job budgets can yield fewer leads.
Authorized TinyFish directory candidate lookups use
`TINYFISH_MAX_PARALLEL_SEARCHES` concurrent searches (default 1, maximum 3).
The job reserves step budget before dispatch. Duplicate public queries are
skipped. Stop prevents queued lookups from starting; in-flight synchronous
HTTP requests complete or reach their configured timeout. ASK progress shows
searching, company website checks, contact verification and result preparation
from persisted job events. Evidence-supported lead names and source links can
appear before the full answer, with contact details shown after verification.
Completed job usage records total duration, first evidence-supported lead time,
search attempts, searches with results and provider errors. Empty search results
are counted separately from provider errors.
Email display prioritizes sales, then import/export, then general business
addresses. A contact is linked to its fetched page and retrieval date. Website
ownership is marked as reviewed only when it matches an existing verified
marketplace profile. Otherwise it remains unverified. Different values for the
same contact purpose are shown for human review rather than silently merged.

The session must opt in to public web search and licensed directory searches.
The existing paid-provider gate, TinyFish configuration, Local Only policy and
job time/step/URL limits also apply. A company profile never establishes active
buying demand. Only an original, recently checked open notice with dates can
establish that status. Search results can contain fewer companies than requested.

## Local verification

Start the local database, API and frontend with `./scripts/start_local.ps1`
from the repository root. Open http://127.0.0.1:3001/ask. Use a synthetic
account and ask “Find UAE buyers for Indian basmati rice.” Review the Leads
tab, open the evidence link and save a suitable lead to the shortlist.
If no eligible source is available, review the provider status and web
consent settings. A directory reference alone is not a company lead.

### Public sourcing in Finder

Sign in and open Buyer Finder or Supplier Finder, then select **Research public
business contacts**. Enter the commodity and company country, optionally select
a trade counterpart, and choose a configured model under AI model and privacy
settings. Public web consent is separate from cloud model consent. Local Only
blocks web research. Start the request explicitly and use the job panel to
inspect progress, cancel or retry a failed job. The last job ID is retained
for the current browser session and checked against the signed-in account.

Finder uses the existing ASK research queue and shortlist endpoint. Contact
values are observations from public pages. A matching email domain does not
prove ownership or deliverability. Directory title matches are unverified
references for manual review. A page mentioning a trade direction or sourcing
statement does not establish a current order. Missing fields remain unavailable.
The RFQ action opens the existing draft form without publishing it.

For local setup, follow the server environment example above and restart the
API and worker after changing configuration. Configure AI credentials in
Settings → AI Providers. A paid cloud model also requires workspace routing
permission and explicit per-request consent and budget. TinyFish use can incur
charges even with a local answer model. Keep paid integration settings disabled
until an operator approves usage. No live provider connection is implied by
these settings.
## Public buying requirements

Buyer Finder → Public requirements → Research public RFQs searches public notices through the existing ASK research job. ASK also recognizes requests such as “Find recent UAE buying requirements for basmati rice” and “Show agricultural RFQs published in the last 7 days.” Use the finder filters for buyer country, delivery country, minimum quantity, publication dates and closing dates. Quantity filters compare kilograms and metric tonnes. Missing fields cannot satisfy a corresponding filter.

Search snippets and company profiles do not establish demand. The notice extractor requires a fetched page with a notice title and an explicit commodity field. It supports labeled lines, definition lists and Markdown tables. An active status additionally requires a matching buyer and notice reference, a matching declared issuer host or government domain, explicit open status, a future closing date, a publication date and a check within 24 hours. A canonical URL, when provided, must match the fetched URL. The closing day remains unknown because a time zone or deadline time may be missing. Past closing dates are expired. Reopened results are reassessed. These checks do not independently establish issuer identity or authenticity. Potential buyers remain in the separate buyer-profile results.

When multiple notices are available, an explicitly selected and authorized model can order the extracted records by relevance. Its response must be a permutation of the supplied indices. It cannot add or edit facts, contacts or sources. Active records remain ahead of unknown and expired records. Cloud ordering requires the existing provider permission, consent and budget. Failure leaves the extracted records intact.

The extractor currently recognizes English labeled fields in page text. Unstructured notices, inaccessible pages and notices lacking issuer or date evidence may be omitted or shown as unknown. Directory sources remain references when automated reuse permission is unconfirmed. No contacts or purchasing intent are inferred. Public contact observations do not establish ownership or deliverability.

Shortlisting stores the selected notice and source in the caller's private research shortlist. Preparing an RFQ opens the existing draft form for review. Neither action sends messages or publishes an RFQ.

Local use starts with `./scripts/start_local.ps1` from the repository root on Windows. Public research requires web consent and the configured public-search policy. TinyFish requires server-side configuration and explicit authorization for potentially paid usage. Keep keys in the server's local environment file or secret store, never in browser configuration. Local Only blocks cloud research. Synthetic tests exercise the notice parser, filtering and private shortlist without contacting providers.

### Lead ranking

Company discovery ranks exact commodity and role evidence first, then the
requested country, a recently checked open original notice, and the weighted
score. The score weights commodity 34%, country 21%, activity 18%, trade
direction 12%, supported business contacts 10%, and dated evidence 5%.
Potential buyers receive partial activity credit. Official contact credit
requires a reviewed website match and a matching published excerpt.
Publication age is distinct from retrieval time. Sources older than 180 days
are flagged, and undated evidence receives no freshness credit.

Search snippets guide which public pages to inspect and never establish a
lead. Duplicate company names are merged only with a matching country, or
when the website identity matches. Saved results retain their rank. Reopening
results rechecks the 24-hour notice window and flags stale rankings for a
fresh search. Search and fetch coverage remain limited by the configured
budgets, and a search may return fewer leads than requested.

### Natural-language sourcing filters

ASK extracts commodity/variety, company role, trade countries, quantity and
MOQ bounds, price basis, currency, publication dates and contact requirements
before applying evidence filters. The answer shows the interpreted filters.
An unqualified "recent" means the last 30 days; removing outdated results
requires dated evidence within 180 days. Explicit commercial bounds require
published, non-conflicting terms. Mass comparisons support kilograms and metric
tonnes. Ambiguous tons or dollar currencies need clarification, and currency
conversion is not performed.

Follow-ups such as "only UAE companies", "show email and phone" and
"compare the first three" reuse the caller's saved conversation evidence.
Saved buying notices are reclassified using their original check timestamp
when reused. Refresh the search to establish whether a notice is still open.
Shortlist comparisons use authorized saved records and retain original
currencies and units. Marketplace selections are limited to four listings;
the combined shortlist comparison is bounded to ten records. Missing prices,
quantities or contact evidence remain unavailable. Search and page retrieval
still depend on configured provider permissions and budgets.

“Find 5 more” runs a fresh permitted search and excludes companies previously
shown in the same authorized conversation by website or normalized company
name and country. “Only show companies with official websites” requires a
reviewed marketplace website match. Search results alone do not prove website
ownership. ASK states which commodity, country and company type were inherited
from the previous search. Follow-ups without a usable prior search ask for
clarification. Original source links and retrieval dates remain attached to
reused results, and time-sensitive requirements need a fresh check.

The existing ASK memory panel supports review, editing, disabling and
deletion. Enabled memories are scoped to the requesting user and organization.
Recognized saved preference keys are `preferred_commodity`, `target_country`,
`minimum_quantity`, `preferred_currency` and
`required_business_contacts`. A single supported commodity or country fills
missing search details. Minimum quantity filters published buying requirements;
company profiles without published quantities retain an unknown quantity.
Required business contacts filter leads. Preferred currency is displayed as context without
converting prices. Explicit question details take precedence. Preferences
are never treated as evidence of buyer activity or contact ownership.

Supplier searches keep origin and destination separate across short follow-ups.
"Show only Indian exporters" retains the earlier destination; "suppliers below
10 tonnes MOQ" requires an explicitly sourced MOQ and excludes unknown values.
Supplier research tables show sourced MOQ and original-currency price when
published, with missing terms labeled unavailable. A request expressly asking
for published supplier contacts excludes profiles without those contact types.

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
