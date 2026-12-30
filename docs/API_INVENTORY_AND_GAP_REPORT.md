# API Inventory & Gap Report

Generated automatically by `backend/scripts/audit_api_inventory.py`.

## Summary

- **Total backend `@router` endpoints scanned:** 451
- **Router files scanned:** 34
- **Frontend API path references (`frontend/src/lib`):** 1
- **Mobile API path references (`mobile/src/lib`):** 6
- **Potential duplicate `(METHOD, path)` definitions (across different routers/prefixes):** 0

## Capability Gap Matrix (Phases 3–4)

| Capability | Status | Plan Action |
|---|---|---|
| GLEIF LEI Lookup | `gap` | New adapter + /company-intelligence/discover & /verify |
| SEC EDGAR Submissions | `gap` | New adapter + /company-intelligence/discover & /verify |
| Companies House UK | `gap` | New credential-gated adapter |
| OpenCorporates | `gap` | New credential-gated adapter |
| MCA Open Data (India) | `gap` | New adapter via data.gov.in / portal fallback |
| APEDA / DGFT / GSTIN | `gap` | Existing registry_connectors.py; wrap in unified engine |
| UN Comtrade | `present` | Existing preview in agri_data/market_workspace; unify |
| Company Entity Matching | `gap` | New /company-intelligence/entities/match |
| Lead Scoring | `gap` | New deterministic /company-intelligence/score |
| Export Compliance Checklist | `gap` | New /company-intelligence/compliance/checklist |
| Public Contact Discovery | `gap` | New SSRF-guarded JSON-LD/meta extractor |
| Async Research Queue (Ollama) | `gap` | New tenant-isolated /company-intelligence/research/jobs |
| Global RFQ Endpoints | `present` | Existing rfqs.py; add /company-intelligence/rfqs/intelligence |

## Route Count by Router File

| Router File | Endpoints |
|---|---|
| `backend/app/api/ask.py` | 59 |
| `backend/app/api/v1/account_workspace.py` | 4 |
| `backend/app/api/v1/admin.py` | 9 |
| `backend/app/api/v1/admin_operations.py` | 9 |
| `backend/app/api/v1/agent_approvals.py` | 3 |
| `backend/app/api/v1/agent_memory.py` | 5 |
| `backend/app/api/v1/agri_data.py` | 19 |
| `backend/app/api/v1/ai_providers.py` | 5 |
| `backend/app/api/v1/ai_routing.py` | 10 |
| `backend/app/api/v1/ai_workspace.py` | 16 |
| `backend/app/api/v1/auth.py` | 10 |
| `backend/app/api/v1/billing.py` | 22 |
| `backend/app/api/v1/business_intelligence.py` | 16 |
| `backend/app/api/v1/catalog.py` | 13 |
| `backend/app/api/v1/document_intelligence.py` | 13 |
| `backend/app/api/v1/email.py` | 2 |
| `backend/app/api/v1/enterprise.py` | 26 |
| `backend/app/api/v1/health.py` | 5 |
| `backend/app/api/v1/integrations.py` | 16 |
| `backend/app/api/v1/leads.py` | 4 |
| `backend/app/api/v1/localization.py` | 5 |
| `backend/app/api/v1/market_workspace.py` | 7 |
| `backend/app/api/v1/marketplace_trust.py` | 12 |
| `backend/app/api/v1/messaging.py` | 8 |
| `backend/app/api/v1/orders.py` | 9 |
| `backend/app/api/v1/outreach.py` | 27 |
| `backend/app/api/v1/platform.py` | 7 |
| `backend/app/api/v1/research_reports.py` | 12 |
| `backend/app/api/v1/rfqs.py` | 20 |
| `backend/app/api/v1/sourcing.py` | 12 |
| `backend/app/api/v1/support.py` | 24 |
| `backend/app/api/v1/trade_operations.py` | 20 |
| `backend/app/api/v1/trade_opportunities.py` | 16 |
| `backend/app/api/v1/verification.py` | 6 |
