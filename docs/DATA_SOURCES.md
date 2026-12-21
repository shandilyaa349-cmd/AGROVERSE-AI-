# AGROVERSE AI — Authorized Trade Data & Reference Sources

The [agricultural data workspace guide](AGRICULTURAL_DATA_WORKSPACE.md) documents current import controls, price provenance, source access and local verification.

The [global trade opportunities guide](GLOBAL_TRADE_OPPORTUNITIES.md) covers
market comparisons, public preview access, scoring and monitoring.

**Date Checked:** 2026-12-08 | **Owner:** Role 1 (Research & Product)

---

## 1. Strict Boundary: Aggregate Trade Statistics vs. Company Shipments vs. Opt-In Contacts

AGROVERSE AI enforces a **hard separation** across three distinct intelligence layers:

| Data Class | Purpose | Examples | Allowed Contact / Publishing? |
|---|---|---|---|
| **Aggregate Trade Statistics** | Market sizing, HS demand trends, partner-country import/export flows, mandi price benchmarks | UN Comtrade, FAOSTAT, ITC Trade Map, APEDA AgriExchange macro stats, AGMARKNET, data.gov.in | **NO.** Zero personal or firm-level contact records. Aggregate country/HS stats MUST NEVER be converted into fictional company shipment records or synthetic buyers. |
| **Company Shipment & Registry Evidence** | Verifying legal existence, food safety/export licenses, or authorized shipment history | DGFT IEC, GSTIN, MCA CIN/LLPIN, APEDA RCMC, FSSAI FoSCoS, UK Companies House, EU VIES, licensed shipment feeds | **Verification & Provenance Only.** Record exact source URL, period, scope, status (`verified`, `restricted_manual`, `not_found`, `stale`), and limitations. Do not infer active buying solely from historical registration. |
| **Permitted / Opt-In Business Contacts** | Buyer & supplier discovery, RFQs, quotes, human-approved outreach drafts | Registered AGROVERSE AI companies (`public_contact_opt_in = true`), official published company contact pages, user-imported opt-in B2B directories | **Controlled.** Distinguish listed public business contacts from independently confirmed contacts. No private personal emails/phones, no mailbox probing, and explicit human approval before any outbound email. |

---

## 2. Section 5.7 Official Candidate Sources Capability & Access Matrix (Verified 2026-12-08)

### A. India Official & Agricultural Portals

| Source Key | Portal / Endpoint URL | Live Probe (`2026-12-08`) | Data Class & Fields | Auth / Access Mode | License / Reuse Conditions | Rate Limits, Quotas & Technical Constraints | Operational Status & Fallback |
|---|---|---|---|---|---|---|---|
| `DGFT` | `https://www.dgft.gov.in/` | `HTTP 200 OK` (CloudFront) | **Registry / Policy:** 10-digit IEC, e-RCMC framework, Foreign Trade Policy notices | Public web UI (CAPTCHA/login gated for bulk IEC); official B2B API via API Setu / partner onboarding | GoI terms; never bypass CAPTCHA or automate gated lookups | CloudFront + anti-bot protections on interactive IEC forms | **`restricted_manual` (API when configured).** Exporter uploads IEC PDF -> moderator verifies with source URL/date/scope. |
| `GST` | `https://www.gst.gov.in/` | `HTTP 200 OK` | **Registry:** GSTIN taxpayer status, legal name, state, active/cancelled state | Public search CAPTCHA-gated; official APIs via GSTN Developer Portal / GSP onboarding (DSC + auth token) | GSTN compliance & data privacy rules; no unauthorized scraping | Regulated GSP quotas; public UI uses CAPTCHA | **`restricted_manual` (GSP API optional).** Manual verification workflow or authorized GSP adapter when configured. |
| `MCA` | `https://www.mca.gov.in/` | `HTTP 000` (timeout/blocked under automated UA) | **Registry:** CIN/LLPIN, company master data, incorporation status | Official feeds via API Setu / authorized KYB gateways; public portal is anti-bot/CAPTCHA protected | MCA-21 terms; bulk scraping prohibited | Strict portal anti-automation; automated check timed out | **`restricted_manual` / `unavailable_direct`.** Record status honestly; support manual evidence upload or API Setu when onboarded. |
| `APEDA` | `https://apeda.gov.in/` | `HTTP 200 OK` (`frame-ancestors 'none'`) | **Registry / Export Stats:** Scheduled agri-export rules, TraceNet/Hortinet, RCMC framework | Public web pages; no open unauthenticated REST JSON API | GoI / APEDA attribution; no unauthorized contact harvesting | Standard web portal; strict CSP | **`public_web` + `manual_review`.** Manual e-RCMC evidence verification; permitted CSV/report imports. |
| `AGRI_EXCHANGE` | `https://agriexchange.apeda.gov.in/` | `HTTP 200 OK` | **Aggregate Export Stats & Trade Leads:** Commodity/country exports, market intelligence | Public web dashboards | GoI / APEDA public portal terms | No documented open public JSON API | **`manual_import` + `fetch_public`.** Import permitted APEDA report exports into `trade_observations`. |
| `FARMER_CONNECT` | `https://farmerconnect.apeda.gov.in/` | `HTTP 200 OK` | **Directory / FPOs:** Registered farmers & FPOs (where publicly listed) | Public portal views | APEDA portal terms; respect privacy & opt-outs | Web portal only; no bulk public API | **`public_web_read_only`.** Read permitted public listings with provenance; never harvest private contacts. |
| `FSSAI_FOSCOS` | `https://foscos.fssai.gov.in/` | `HTTP 200 OK` | **Registry:** Food Business Operator (FBO) license/registration number & validity | Public web search (CAPTCHA/form); automated access via API Setu / authorized gateways | FSSAI terms; no automated scraping | Form/CAPTCHA controls on public UI | **`restricted_manual` (API Setu optional).** Moderator verifies uploaded FSSAI certificate/number. |
| `AGMARKNET` | `https://agmarknet.gov.in/` | `HTTP 200 OK` | **Aggregate Price/Arrival Stats:** Daily mandi commodity arrivals & modal prices | Web portal + datasets published via `data.gov.in` OGD API | GoI / DMI attribution; informational disclaimer | Direct `data.gov.in` resource API requires free OGD API key | **`manual_import` + `data_gov_in_adapter` (when OGD key set).** |
| `E_NAM` | `https://www.enam.gov.in/` | `HTTP 000` (timeout under 8s automated check) | **Mandi Market Data:** APMC mandi trade notices & price bulletins | Restricted to ecosystem participants / portal UI | SFAC / GoI terms; no open commercial developer API | Timeout/gated on automated fetch | **`restricted_manual` / `unavailable_direct`.** Record limitation; use AGMARKNET/`data.gov.in` for mandi prices. |
| `TRADE_CONNECT` | `https://www.trade.gov.in/` | `HTTP 200 OK` | **Trade Resources:** Export promotion schemes, tariff/market guides | Public portal | GoI DGFT/Commerce terms | Web pages only | **`fetch_public`.** Permitted public page fetch for trade guidance with citations. |
| `DATA_GOV_IN` | `https://www.data.gov.in/` | `HTTP 200 OK` | **Aggregate Open Datasets:** Ministry agri/mandi/export JSON/CSV resources | Free registered **API Key** (server-side proxy only; never expose in `NEXT_PUBLIC_*`) | India NDSAP Open Government Data license (attribution required) | API key required per resource ID; paginated JSON/CSV | **`live_when_configured` + `manual_import`.** |

### B. International Official Trade & Entity Registries

| Source Key | Portal / Endpoint URL | Live Probe (`2026-12-08`) | Data Class & Fields | Auth / Access Mode | License / Reuse Conditions | Rate Limits, Quotas & Technical Constraints | Operational Status & Fallback |
|---|---|---|---|---|---|---|---|
| `UN_COMTRADE` | `https://comtradeapi.un.org/public/v1/preview/C/A/HS` | `GET ?reporterCode=699&period=2023&cmdCode=1006&flowCode=X` -> **HTTP 200 OK** (`163` rows, `2.23s`) | **Aggregate Trade Flows:** Bilateral HS trade value (FOB/CIF USD), net weight (kg), partner, year | **Public preview:** No key required.<br>**Full API:** Subscription key (`comtradeplus.un.org`) | UN Data Terms of Use; UNSD attribution required; bulk commercial resale restricted | Preview capped at **500 records/call**, single period/cmdCode slice, rate-limited | **`live_public_preview` + local cache + manual import.** Works zero-key out of the box. |
| `FAOSTAT` | `https://bulks-faostat.fao.org/production/Trade_CropsLivestock_E_All_Data_(Normalized).zip`<br>`https://fenixservices.fao.org/faostat/api/v1/en/definitions/domain` | Bulk ZIP `HEAD` -> **HTTP 200 OK** (`273,514,210` B).<br>`fenixservices` -> **HTTP 521**.<br>`faostatservices` -> **HTTP 401**. | **Aggregate Crop & Trade Stats:** Country-level crop production & trade time series | Public bulk ZIP downloads (no key) | FAO Terms / CC BY 4.0 (attribution required; check dataset metadata for non-commercial clauses) | Bulk ZIP ~261 MB — ingest once & cache; live `fenixservices` API unreliable (`521`) | **`bulk_import` (primary) + local cache.** Never rely on live `fenixservices` API at request time. |
| `ITC_TRADE_MAP` | `https://www.trademap.org/` | `HTTP 403` (anti-bot/login wall under automated UA) | **Aggregate Trade Stats:** Bilateral monthly/annual trade indicators | Web account (free registration for UI) or paid enterprise data feed | UN/ITC terms: personal/research use; mass scraping & commercial redistribution prohibited | Automated HTTP blocked (`403`); paid enterprise license needed for API/bulk | **`restricted_manual`.** Do not scrape; use UN Comtrade + FAOSTAT for automated aggregate flows. |
| `UK_COMPANIES_HOUSE` | `https://find-and-update.company-information.service.gov.uk/` | `HTTP 200 OK` | **Registry (UK):** Company number, legal name, status, registered office, SIC codes | Free registered REST API key (HTTP Basic Auth, username=key, empty password) | UK Open Government Licence / Companies House developer terms | **600 requests per 5 minutes** per key (`HTTP 429` above limit) | **`live_when_configured` + `fetch_public` fallback.** |
| `EU_VIES` | `https://ec.europa.eu/taxation_customs/vies/` | `HTTP 200 OK` | **Registry (EU VAT):** VAT number validity, member state, trader name/address (varies by state) | Free official EU Commission SOAP/REST check (no key required) | EU Commission VIES terms; validation only, not commercial directory harvesting | Strict per-member-state concurrency caps (`MS_MAX_CONCURRENT_REQ` / `MS_UNAVAILABLE`) | **`live_public_check` (with backoff & manual fallback).** |
| `OPT_IN_DIR` | Tenant-supplied / official company contact pages | N/A | **Opt-In Business Contacts:** Business inquiry email, phone, website, HS focus | Explicit tenant consent / provenance URL | DPDP Act 2023, GDPR, CAN-SPAM / PECR; explicit opt-out suppression | Subject to `org_quotas` & human approval gates | **`manual_import` + `fetch_public`.** No guessed emails; manual approval required before send. |

### C. Problem 5 implementation status

The application now has a single durable aggregate-flow ingestion path. The adapter result is not considered durable until `persist_aggregate_flows` upserts it into `trade_observations`. The database migration adds explicit `source_id`, `dataset_id`, `retrieved_at`, `quantity_unit`, `trade_flow`, `license_name`, and `is_demo` fields; existing fixture rows are backfilled as `unknown`/demo-safe values by migration defaults.

Live access remains source-specific and honest:

- **UN Comtrade:** opt-in public preview without a key, or full API with `UN_COMTRADE_SUBSCRIPTION_KEY`; country inputs are normalized to current UN Comtrade reporter/partner codes (India `IN` -> `699`, while `356` is historical).
- **FAOSTAT:** opt-in production API adapter using `https://faostatservices.fao.org/api/v1/en` and the `TM` trade domain. Bulk ZIP remains the preferred large historical backfill because it is more reliable than request-time pulls.
- **APEDA:** AgriExchange reports are public, but no documented open REST JSON endpoint is assumed. Configure only an approved operator endpoint with `APEDA_API_BASE_URL`, `APEDA_API_PATH`, and `APEDA_API_KEY`; otherwise use report export/manual import with provenance. e-RCMC verification, when an approved registry endpoint is available, uses separate `APEDA_REGISTRY_API_BASE_URL`, `APEDA_REGISTRY_API_PATH`, and `APEDA_REGISTRY_API_KEY` variables.
- **DGFT:** TradeStat/API Setu access is onboarding/permission based. Configure only an approved operator endpoint with `DGFT_API_BASE_URL`, `DGFT_API_PATH`, and `DGFT_API_KEY`; otherwise the aggregate adapter remains restricted/manual. IEC verification, when an approved registry endpoint is available, uses separate `DGFT_REGISTRY_API_BASE_URL`, `DGFT_REGISTRY_API_PATH`, and `DGFT_REGISTRY_API_KEY` variables. CAPTCHA/manual evidence remains the fallback.
- **Other protected registries:** GSTIN, MCA CIN/LLPIN, FSSAI, and country-specific authorities may use the generic `REGISTRY_API_BASE_URL`, `REGISTRY_API_PATH`, and `REGISTRY_API_KEY` contract when an approved partner endpoint is available. The request includes registry type and country; ambiguous or non-explicit responses remain `restricted_manual`.

Scheduled target:

```text
python -m scripts.sync_trade_data --source all --hs-code 100630 --reporter IN --partner AE --year 2025
```

The target reads server-side environment variables, rate-limits each adapter, persists only aggregate flows, and never writes contacts. It does not claim that a provider is live when credentials or approval are missing.

---

## 3. Clean-Room Reference Observations (Alibaba, TinyFish, Ollama, SearXNG, MCP)

1. **`https://www.alibaba.com/` (Clean-Room Marketplace Workflow Reference):**
   - Public homepage & `robots.txt` (`HTTP 200 OK`) inspected; live browser inspection (`Board #15`) captured search/filter/RFQ patterns and agriculture UX friction (unit mismatch, non-ag pollution) to eliminate. Zero branding, assets, CSS, or private APIs copied.
2. **`https://github.com/alibaba`:**
   - Inspected top 20 public repos (`docs/craft_anything_evidence/github_alibaba_repos.json`): `MIT` / `Apache-2.0` licenses on standard tools; none imported.
3. **`https://www.tinyfish.ai/` & `https://docs.tinyfish.ai/` (Clean-Room ASK Functional Reference):**
   - Inspected `2026-12-08` (`HTTP 200 OK`, `robots.txt` permits public docs). Functional concepts mapped (`Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`). TinyFish cloud APIs (`X-API-Key`, wallet-billed beyond free Search/Fetch tiers) are **optional and disabled by default** (`Off`).
   - ASK now includes an opt-in server-side adapter for TinySearch and TinyFetch. Enable only with `ASK_OPTIONAL_INTEGRATIONS_ENABLED=true`, `TINYFISH_ENABLED=true`, `TINYFISH_MODE=fallback|primary`, and a server-only `TINYFISH_API_KEY`. The default remains local deterministic/SearXNG/Ollama.
   - TinyFish results are mapped into the existing evidence schemas, retain source URLs and retrieval timestamps, fence untrusted page text, and preserve per-URL failures. TinyAgent/TinyResearch/TinyBrowser lifecycle methods are available through the same guarded client for future explicit connector workflows; no cloud call is made automatically.
4. **Local-First Engines (`Ollama`, `SearXNG`, `MCP`):**
   - `https://docs.ollama.com/capabilities/tool-calling` (`HTTP 200 OK`): `POST /api/chat` supports `tools` array and `format` JSON Schema.
   - `https://docs.searxng.org/dev/search_api.html` (`HTTP 200 OK`): Private SearXNG `/search?q=...&format=json&categories=...&language=...&pageno=...&safesearch=...` (requires `format: json` enabled in private `settings.yml`).
   - `https://modelcontextprotocol.io/` (`HTTP 200 OK`): Standard bidirectional MCP protocol (Streamable HTTP / reviewed local stdio).
