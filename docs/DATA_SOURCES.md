# AGROVERSE AI — Authorized Trade Data & Reference Sources

**Date Checked:** 2026-12-08 | **Owner:** Role 1 (Research & Product)

---

## 1. Strict Boundary: Aggregate Trade Statistics vs. Permitted Buyer Contacts

AGROVERSE AI enforces a **hard separation** between macro trade statistics and contactable business entities:

| Data Class | Purpose | Examples | Allowed Contact / Outreach? |
|---|---|---|---|
| **Aggregate Trade Statistics** | Market sizing, HS demand trends, partner-country import/export flows, unit price benchmarks | UN Comtrade HS trade flows, FAOSTAT crop/trade series, APEDA Agri Exchange country/commodity exports | **NO.** Contains zero personal or firm-level contact records. Never infer or fabricate buyer emails/phones from aggregate flows. |
| **Permitted / Opt-In Business Entities** | Buyer & supplier discovery, RFQs, quotes, approved outreach drafts | Registered AGROVERSE AI companies (`public_contact_opt_in = true`), user-imported opt-in B2B directory CSVs with provenance, APEDA registered exporter lists where publicly permitted | **YES (Controlled).** In-platform messaging or individually human-approved outreach drafts only (`approved_by_user_id` + `approved_at`). Zero mass unsolicited email or automated calls. |
| **Verification Registries** | Confirming exporter/business legal identity | DGFT IEC, GSTIN, APEDA e-RCMC, FSSAI, national company registries | **Identity Verification Only.** Requires official API credentials or manual reviewer evidence check; never exposed publicly in raw form. |

---

## 2. Trade Data & Verification Sources Matrix (Verified 2026-12-08)

| Source ID | Source & Portal URL | Live HTTP Probe (2026-12-08) | Data Type | Auth / Credentials | Rate Limits & Technical Constraints | License & Terms of Use | AGROVERSE Integration Mode & Unknowns |
|---|---|---|---|---|---|---|---|
| `UN_COMTRADE` | **UN Comtrade Public API v1**<br>https://comtradeapi.un.org/public/v1/preview/C/A/HS | `GET ?reporterCode=699&period=2023&cmdCode=1006&flowCode=X` -> **HTTP 200 OK** (`count: 163`, `elapsedTime: 2.23 secs`, FOB USD & `netWgt` kg returned). Bare `HEAD` without query returns `404`. | Aggregate bilateral trade flows by HS code, year, reporter, partner (`is_aggregate = true`) | **Public preview:** No API key required.<br>**Full API:** Subscription key via `comtradeplus.un.org` (`Ocp-Apim-Subscription-Key`) | Public preview capped at **500 records/request**, single period/commodity slice; rate-limited on rapid polling. Authenticated free tier up to ~500 calls/day (verify current portal quota before production). | **UN Data Terms of Use / UN Comtrade Usage Agreement:** Analytical & statistical use with attribution to UNSD / UN Comtrade; bulk commercial re-dissemination restricted. | **Live-when-configured + local cached observations.** Default adapter fetches public preview conservatively with backoff & caches in `trade_observations`; works offline with bundled/manual JSON/CSV fixtures. |
| `FAOSTAT` | **FAOSTAT (FAO Food & Agriculture Data)**<br>Bulk: `https://bulks-faostat.fao.org/production/Trade_CropsLivestock_E_All_Data_(Normalized).zip`<br>API: `https://fenixservices.fao.org/faostat/api/v1/en/definitions/domain` | Bulk ZIP `HEAD` -> **HTTP 200 OK** (`273,514,210` bytes, S3, Last-Modified `2026-07-24`).<br>`fenixservices` API -> **HTTP 521** (origin down at check time).<br>`faostatservices` API -> **HTTP 401** (CloudFront auth). | Aggregate country-level crop production & agri-trade time series (`is_aggregate = true`) | None for public bulk ZIP downloads; `faostatservices` CloudFront endpoint returned 401. | Bulk Trade ZIP is ~261 MB compressed; avoid repeated downloads — ingest once & cache locally. Live API (`fenixservices`) intermittently unstable (observed HTTP 521). | **FAO Terms / CC BY 4.0** (verify dataset-specific metadata; attribution to FAO required; no implied FAO endorsement; check commercial-promotion restrictions on legacy CC BY-NC-SA datasets). | **Bulk/Manual CSV-ZIP Import Mode (primary)** + optional cached observations. Do NOT depend on live `fenixservices` availability for core marketplace flows. |
| `APEDA` | **APEDA & Agri Exchange Portal**<br>https://apeda.gov.in/<br>https://agriexchange.apeda.gov.in/ | Both returned **HTTP 200 OK** (strict CSP `frame-ancestors 'none'`). | India agri-export commodity/country reports, product profiles, TraceNet/Hortinet traceability links, e-RCMC framework | Public web pages; no unauthenticated open JSON REST API documented for automated scraping or bulk RCMC verification. | Standard portal web limits; CSP & government portal terms prohibit abusive scraping. | Government of India / APEDA public portal terms; attribution required; no unauthorized automated harvesting of exporter personal contacts. | **Manual Export Import + Manual Verification Review.** Analysts/users upload permitted APEDA CSV/report exports into `trade_observations`; moderators manually verify APEDA e-RCMC PDFs in `verification_records`. **Unknown:** Whether formal institutional API access can be requested by an entity post-incorporation. |
| `DGFT` | **DGFT (Directorate General of Foreign Trade)**<br>https://www.dgft.gov.in/ | `HEAD` -> **HTTP 200 OK** (CloudFront/Apache). | Importer-Exporter Code (IEC) registry, e-RCMC portal, India Foreign Trade Policy & trade notices | Official IEC verification APIs are gated to authorized government/bank/integrated entities (API Setu / DGFT partner onboarding). | Portal protected by CloudFront; CAPTCHA/session controls on public IEC lookup web UI. | Government of India / DGFT terms; never bypass CAPTCHA or automate gated web lookups. | **Manual Review + Evidence Upload (default); Official API hook when credentials configured.** Exporters submit 10-digit IEC & certificate PDF; moderators verify and record source URL, date, scope, and reviewer ID. **Unknown:** Eligibility & approval timeline for API Setu / DGFT B2B API credentials. |
| `OPT_IN_DIR` | **Opt-In / Permitted Business Directories & User-Supplied Leads** | N/A (user/tenant supplied) | Business entity profiles, opt-in business inquiry emails, HS interests | Explicit tenant consent / provenance declaration (`source_type`, `source_url`, `consent_basis`). | Subject to per-tenant `org_quotas` and rate limits. | Must comply with India **DPDP Act 2023**, GDPR (for EU buyers), CAN-SPAM / PECR opt-out rules. | **Permitted Manual Import (`saved_leads` / `outreach_drafts`).** Every outreach draft requires explicit manual approval before external send; zero automated bulk/unsolicited emails. |

---

## 3. Public Marketplace & Open-Source Reference Assessment (Clean-Room)

### A. `https://www.alibaba.com/` (Clean-Room Public Observation)
- **Access Check (`2026-12-08`):**
  - `GET https://www.alibaba.com/` returned **HTTP 200 OK** (`186,216` bytes, no CAPTCHA/punish gate on homepage), title `"Alibaba.com: Manufacturers, Suppliers, Exporters & Importers..."`.
  - `GET https://www.alibaba.com/robots.txt` returned **HTTP 200 OK** explicitly permitting `/product-detail/`, `/showroom/`, `/catalog/*?` and disallowing `/buy/`, `/memberhome/`, `/minisite/`, `/corporations/`, `/buyers/`, `/trade/`, `/member/*/contactinfo.html`, `/buyofferdetail/`, `/search/buyeroffers/`.
  - `craft-anything-cli web-site-open` returned `consent_required` in Clean Room mode (code execution safety gate; respected without workaround).
- **Observed Public Workflow Concepts (Functional Requirements Only — Zero Copied Assets/Code):**
  - Header search across Products / Suppliers / RFQs, category navigation (`Agriculture, Food & Beverage`), MOQ display (`MOQ: 1+`), Verified Supplier badge cues, Buyer Central / RFQ posting entry points.
- **Limitations Recorded:** Deep authenticated buyer-offer/contact pages are disallowed by `robots.txt` and login-gated; Craft Anything browser capture requires explicit user consent (`web_site_open`). AGROVERSE AI implements an original agriculture-only workflow without copying Alibaba branding, CSS, HTML, scripts, images, or private APIs.

### B. `https://github.com/alibaba` Open-Source License Suitability
Inspected top public repositories via `https://api.github.com/orgs/alibaba/repos` on `2026-12-08`:
- **`ice`** (`MIT`, 18,594 stars): React progressive app framework — license compatible, **not needed** since AGROVERSE AI standardizes on Next.js + TypeScript.
- **`page-agent`** (`MIT`, 29,797 stars): In-page JS GUI agent — license compatible, **not needed** for core marketplace.
- **`fastjson2` / `nacos` / `MNN` / `druid` / `open-code-review` / `spring-ai-alibaba`** (`Apache-2.0`): Mostly Java/C++/JVM infrastructure; license compatible (`Apache-2.0`), **not required** for our Python FastAPI + Next.js + PostgreSQL stack.
- **`UnifiedModel`** (`NOASSERTION`): Unclear/custom license — **exclude**.
- **Decision:** Keep AGROVERSE AI lean with standard open-source Python/JS ecosystem packages (`FastAPI` MIT, `SQLAlchemy` MIT, `Alembic` MIT, `Next.js` MIT, `PostgreSQL` PostgreSQL License) and zero unnecessary Alibaba GitHub dependencies.
