# Phase 5 — Provider Activation & Operator Setup Report

## Live Active Providers (No Paid Keys Required)
| Provider ID | Status | Auth | Evidence |
|---|---|---|---|
| `gleif` | **`available`** | Keyless (CC0-1.0) | 860 real records / 795 verified LEI |
| `sec_edgar` | **`available`** | Keyless + `SEC_EDGAR_USER_AGENT` | Verified HTTP 200 |
| `wikidata` | **`available`** | Keyless (CC0-1.0) | Verified HTTP 200 (`P856` website discovery) |
| `world_bank` | **`available`** | Keyless (CC BY 4.0) | Verified HTTP 200 (2023–2025 food import shares) |
| `un_comtrade` | **`preview`** | Keyless Preview (`UN_COMTRADE_PUBLIC_PREVIEW_ENABLED=true`) | All 5 target corridors HTTP 200 |
| `public_website` | **`available`** | Keyless (SSRF + `robots.txt` guarded) | JSON-LD / OpenGraph extraction |

## Credential-Gated Providers (Exact Operator Setup Steps)
No fake keys were created. Configure these in `.env` after obtaining legitimate access:

1. **UK Companies House (`companies_house`):** Register free account at `https://developer.company-information.service.gov.uk/`, create a REST API key, and set `COMPANIES_HOUSE_API_KEY=<key>` (or `UK_COMPANIES_HOUSE_API_KEY=<key>`).
2. **India MCA Open Data (`mca_india`):** Register free account at `https://www.data.gov.in/`, get your OGD API key and MCA resource UUID, and set `DATA_GOV_IN_API_KEY=<key>` and `MCA_API_RESOURCE_ID=<uuid>`.
3. **OpenCorporates (`opencorporates`):** Request an API token at `https://opencorporates.com/api_accounts/new` (verify commercial licensing), and set `OPENCORPORATES_API_KEY=<key>`.
4. **APEDA e-RCMC / DGFT IEC / GSTIN (`apeda_dgft_gstin`):** Complete official partner/API-Setu onboarding and configure `APEDA_REGISTRY_API_*`, `DGFT_REGISTRY_API_*`, `GSTIN_REGISTRY_API_*` in `backend/.env`.
5. **UN Comtrade Full Subscription (`un_comtrade`):** Optionally subscribe at `https://comtradeplus.un.org/` and set `UN_COMTRADE_SUBSCRIPTION_KEY=<key>` to lift preview rate limits.
