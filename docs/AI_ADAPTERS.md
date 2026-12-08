# AGROVERSE AI — Trade Data & AI Adapters (`backend/app/trade_ai/`)

**Owner:** Role 4 (Trade Intelligence & AI)  
**Date:** 2026-12-08  
**Branch:** `staging`

## 1. Architecture Overview

The `app.trade_ai` package isolates all external trade-data integrations, agricultural HS-code taxonomy enforcement, buyer-supplier matching, queued research jobs, optional LLM enrichment, and manually gated outreach drafting behind clean, testable interfaces.

| Module | Responsibility | Key Exports |
|---|---|---|
| `taxonomy.py` | Strict agriculture-only categories & HS validation | `AgricultureTaxonomy`, `validate_agricultural_item`, `resolve_hs_suggestions` |
| `adapters.py` | Authorized trade data adapters + rate limits + provenance | `APEDAAdapter`, `DGFTAdapter`, `UNComtradeAdapter`, `FAOSTATAdapter`, `OptInDirectoryAdapter`, `TradeDataAdapterRegistry` |
| `matching.py` | Explainable RFQ / buyer / supplier multi-factor scoring | `MatchingEngine` |
| `research_runner.py` | Tenant-isolated queued research job execution | `ResearchJobRunner`, `ResearchJobStore`, `InMemoryResearchJobStore` |
| `ai_adapter.py` | Optional Ollama / OpenAI-compatible + zero-key fallback | `AIAdapterManager`, `OllamaAIAdapter`, `OpenAICompatibleAIAdapter`, `DeterministicFallbackAIAdapter` |
| `outreach.py` | Single-recipient outreach drafts with manual approval gate | `OutreachDraftService`, `OutreachTransport`, `LocalOutboxTransport` |
| `router.py` | FastAPI `APIRouter` and dependency container | `create_trade_ai_router`, `TradeAIDependencies`, `TradeAIContext` |

---

## 2. Authorized Trade Data Adapters & Provenance Rules

### Strict Separation: Aggregate Trade Flows vs. Opt-In Contacts
- **Statistical Portals (`APEDA`, `DGFT`, `UN Comtrade`, `FAOSTAT`):**
  - `provides_contact_data = False`
  - `data_category = aggregate_trade_flow`
  - Provide only macro/bilateral commodity volume & USD value observations by HS code, reporter, partner, and period.
  - **Zero fabricated companies, leads, or demand.**
- **Permitted Business Contacts (`OptInDirectoryAdapter`):**
  - `provides_contact_data = True`
  - `data_category = opt_in_contact`
  - Rejects any record lacking `opt_in_verified=True`, `opt_out_checked=True`, a documented `consent_basis`, and at least one valid agricultural HS code or category.

### Operational Modes
Every statistical adapter supports two explicit modes:
1. **`manual_import` (Default / Zero-Key):** Accepts validated JSON/CSV payloads via admin-only `POST /api/v1/trade-ai/adapters/import-flows`, stamping `ProvenanceMetadata` (`source_id`, `source_url`, `dataset_id`, `license_name`, `terms_summary`, `retrieved_at`, `is_demo`).
2. **`live_when_configured`:** Activated **only** when explicit official credentials/flags are configured in environment variables (`APEDA_API_BASE_URL` + `APEDA_API_KEY`, `DGFT_API_BASE_URL` + `DGFT_API_KEY`, `UN_COMTRADE_SUBSCRIPTION_KEY`, or `FAOSTAT_LIVE_ENABLED=true`). Otherwise `fetch_live_flows()` returns `status="not_configured"` with an empty result set and never fabricates records.
- Every live call passes through `SlidingWindowRateLimiter` enforcing per-minute and per-day caps.

---

## 3. Optional AI Adapters & Zero-Key Operation

Core marketplace discovery, HS code suggestions, matching, research jobs, and outreach draft generation **work completely offline with zero paid API keys**.

### Resolution Order (`AGROVERSE_AI_PROVIDER`)
- `auto` (default):
  1. `OpenAICompatibleAIAdapter` — used if both `OPENAI_COMPAT_BASE_URL` and `OPENAI_COMPAT_API_KEY` are configured.
  2. `OllamaAIAdapter` — used if local Ollama (`http://127.0.0.1:11434`, binary `C:\Users\shand\AppData\Local\Programs\Ollama\ollama.exe`) is reachable and the configured `OLLAMA_MODEL` (default `llama3.2:3b`) is available.
  3. `DeterministicFallbackAIAdapter` — rule- and taxonomy-based zero-key fallback.
- `ollama` / `openai_compatible` / `deterministic`: pins selection (still falling back safely to `deterministic` via `generate_safe()` if the external provider times out or errors).
- Token & prompt caps: prompts are bounded (`MAX_PROMPT_CHARS = 4000`) and completions capped (`<= 512` tokens) with strict timeouts (`12s`). Secrets are never logged or returned in API errors.

### Environment Variables
```env
AGROVERSE_AI_PROVIDER=auto
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.2:3b
AGROVERSE_DISABLE_OLLAMA=0
OPENAI_COMPAT_BASE_URL=
OPENAI_COMPAT_API_KEY=
OPENAI_COMPAT_MODEL=gpt-4o-mini

# Optional live statistical portal credentials (otherwise manual_import mode is active)
UN_COMTRADE_SUBSCRIPTION_KEY=
APEDA_API_BASE_URL=
APEDA_API_KEY=
DGFT_API_BASE_URL=
DGFT_API_KEY=
FAOSTAT_LIVE_ENABLED=false
```

---

## 4. User-Controlled Outreach & Manual Approval Gate

`OutreachDraftService` enforces hard compliance controls:
1. **No Bulk/Unsolicited Outreach:** `is_bulk=True` or multi-address recipients (`,` / `;`) raise `BulkOutreachProhibitedError` (HTTP `422`).
2. **Opt-In & Opt-Out Screening:** `opt_in_verified=True` is mandatory and any opted-out contact (`register_opt_out`) is blocked from draft creation, approval, and sending (`OptOutViolationError`).
3. **Draft-Only Creation:** Creating a draft puts it in `pending_approval` and never triggers transport.
4. **Edit Invalidates Prior Approval:** Updating `subject` or `body` resets `approval_confirmed=False` and `status=pending_approval`.
5. **Mandatory Separate Approval Before Send:** `send_approved_draft()` rejects any draft not in `approved` state with `approved_by_user_id` and `approval_confirmed=True` (`ApprovalRequiredError`, HTTP `409`), and delegates single-message delivery to `OutreachTransport.send_one(...)`.

---

## 5. Mounting into FastAPI (`@backend` Integration Hook)

`@backend` mounts the router in `backend/app/main.py` via `TradeAIDependencies` (or imports the default `router` directly):

```python
from app.trade_ai import TradeAIDependencies, create_trade_ai_router, matching_service

trade_ai_deps = TradeAIDependencies(
    auth_dependency=your_jwt_context_dependency,   # returns TradeAIContext(user_id, org_id, role)
    candidate_provider=your_db_candidate_loader,    # returns list[MatchCandidate]
    quota_check=your_tenant_quota_check,            # optional @security TenantQuotaManager hook
    # Optional: inject SQLAlchemy ResearchJobStore & transactional email OutreachTransport
)
app.include_router(create_trade_ai_router(trade_ai_deps))
```

### Exposed Routes (`/api/v1/trade-ai`)
- `GET /taxonomy/categories`, `GET /taxonomy/suggest-hs?q=...` (public, zero-key)
- `GET /sources` (alias `/adapters/status`)
- `GET /observations` (alias `/trade-flows`)
- `POST /observations/import` (alias `/adapters/import-flows`, admin/moderator only)
- `POST /adapters/fetch-live` (live-when-configured + rate-limited)
- `POST /match` & `matching_service.match_for_rfq(rfq, candidates)`
- `GET /ai/status`
- `POST /research-jobs`, `GET /research-jobs`, `GET /research-jobs/{job_id}`, `POST /research-jobs/{job_id}/cancel`
- `POST /outreach-drafts`, `GET /outreach-drafts`, `GET /outreach-drafts/{draft_id}`, `PATCH /outreach-drafts/{draft_id}`, `POST /outreach-drafts/{draft_id}/approve`, `POST /outreach-drafts/{draft_id}/reject`, `POST /outreach-drafts/{draft_id}/send` (also mounted at `/outreach/drafts/...`)
