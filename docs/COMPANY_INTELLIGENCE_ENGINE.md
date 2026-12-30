# Autonomous Company Intelligence Engine

Free-first, self-hosted company discovery, verification, entity matching, lead scoring, export compliance, and grounded research queue integrated directly into the existing **AGROVERSE AI** FastAPI backend (`/api/v1/company-intelligence/*`).

## Provider Matrix

| Provider ID | Source | Auth | Default Status | Notes |
|---|---|---|---|---|
| `gleif` | GLEIF Global LEI Index | **Keyless** | `available` | CC0 1.0 universal license; search & LEI verification |
| `sec_edgar` | SEC EDGAR Submissions & EFTS | **Keyless** (User-Agent) | `available` | Set `SEC_EDGAR_USER_AGENT` per SEC fair-access policy |
| `un_comtrade` | UN Comtrade | Preview / Keyed | `unavailable` until opted in | Set `UN_COMTRADE_PUBLIC_PREVIEW_ENABLED=true` or `UN_COMTRADE_SUBSCRIPTION_KEY` |
| `companies_house` | UK Companies House | Free API Key | `unavailable` until key set | Set `COMPANIES_HOUSE_API_KEY` |
| `opencorporates` | OpenCorporates v0.4 | Licensed API Key | `unavailable` until key set | Set `OPENCORPORATES_API_KEY` (review ODbL/commercial terms) |
| `mca_india` | India MCA via `data.gov.in` | Free OGD Key + Resource ID | `unavailable` until set | Set `DATA_GOV_IN_API_KEY` and `MCA_API_RESOURCE_ID` |
| `apeda_dgft_gstin` | APEDA e-RCMC / DGFT IEC / GSTIN | Partner Registry Credentials | `unavailable` until set | Wraps existing `app/services/registry_connectors.py` |
| `public_website` | Public HTML / JSON-LD / OpenGraph | **Keyless** | `available` | SSRF-guarded & `robots.txt` checked; never guesses contacts |

## Environment Variables

```env
COMPANY_INTEL_LIVE_ENABLED=true
COMPANY_INTEL_CACHE_TTL_SECONDS=900
COMPANY_INTEL_REQUEST_TIMEOUT_SECONDS=8.0
SEC_EDGAR_USER_AGENT=AGROVERSE-AI/2.5 (contact@your-domain.example)
COMPANIES_HOUSE_API_KEY=
OPENCORPORATES_API_KEY=
DATA_GOV_IN_API_KEY=
MCA_API_RESOURCE_ID=
UN_COMTRADE_PUBLIC_PREVIEW_ENABLED=false
UN_COMTRADE_SUBSCRIPTION_KEY=
```

## Endpoints (`/api/v1/company-intelligence`)
- `GET /providers/status` — live adapter readiness + discovered public API catalog
- `POST /discover` — multi-provider search with fallback, deduplication, and provenance
- `POST /verify` — cross-registry verification (`verified` / `estimated` / `unverified` / `unavailable`)
- `POST /entities/match` — identifier + normalized name deduplication with confidence scoring
- `GET /buyers-suppliers` — unified internal (RLS-scoped) + external discovery
- `POST /contacts/discover` — SSRF- and `robots.txt`-guarded public metadata contact extraction
- `POST /score` — deterministic 5-factor agricultural B2B lead score
- `GET /compliance/checklist` — origin/destination/HS export compliance checklist
- `GET /trade/summary` — UN Comtrade trade summary
- `GET /rfqs/intelligence` — tenant-scoped RFQ enrichment
- `POST /research/jobs`, `GET /research/jobs`, `GET /research/jobs/{job_id}` — tenant-isolated background research queue with optional local **Ollama** synthesis

## Using `reverse-api-engineer` Safely
`reverse-api-engineer` (`v0.20.0`) is installed globally via `uv tool`. Use it only on owned or explicitly authorized portals where no official API exists:

```powershell
reverse-api-engineer agent -p "fetch public agricultural commodity list with name and hs code" -u "https://your-authorized-portal.example" --headless --dry-run
```

Never use it to bypass authentication, CAPTCHAs, rate limits, or paid API restrictions.

## Related Generated Artifacts
- `docs/api_inventory.json` & `docs/API_INVENTORY_AND_GAP_REPORT.md`
- `docs/OPEN_SOURCE_TOOL_EVALUATION.md`
- `docs/openapi.json` & `docs/postman_collection.json`
