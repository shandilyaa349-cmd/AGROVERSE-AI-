# AGROVERSE AI — Evidence Inventory & Unknowns Register

**Date:** 2026-12-08 | **Owner:** Role 1 (Research & Product) | **Branch:** `staging`

---

## 1. Local Repository & Environment Baseline Evidence

| Evidence ID | Source / Command | Observed Fact | Notes / Constraints |
|---|---|---|---|
| `EV-REPO-01` | `git status; git branch -a` in `d:\AGO AI\Aggro-AI` | On branch `staging`, clean working tree initially containing only `.gitignore` and `LICENSE`; remote `origin/main` only. | Matches freeze report §3; staging branch exists locally, do not push without explicit user authorization. |
| `EV-FREEZE-01` | `C:\Users\shand\Downloads\AGROVERSE_AI_FINAL_FREEZE_REPORT.md` | 139-line frozen specification covering product scope, 6 roles, data model, workflow, and 25 production-readiness checks. | Single baseline document; deviations must be explicitly recorded in `BUILD_REPORT.md`. |
| `EV-CLI-01` | `craft-anything-cli doctor` (`docs/craft_anything_evidence/doctor.json`) | `healthy: true`; Chromium (`chrome.exe`), Antigravity MCP (`31` tools), and local Ollama (`168 ms`) verified available. | `Ghidra`, `adb`, `mitmdump`, `frida` optional & absent (not needed for web clean-room). |
| `EV-CLI-02` | `craft-anything-cli commands` (`docs/craft_anything_evidence/commands_raw.json`) | 334 CLI commands enumerated across 17 toolsets. | Recorded for reproducibility. |
| `EV-CLI-03` | `craft-anything-cli web-site-open --url "https://www.alibaba.com/"` | Returned `code: "consent_required"` in Clean Room mode (`clean_room: true`). | Browser execution via Craft Anything CLI blocked pending interactive approval; not bypassed. |

---

## 3. Clean-Room Public Reference Observations (`EV-REF-*`)

| Evidence ID | Source | Observation Classification | Observed Behavior / Fact | AGROVERSE AI Original Equivalent |
|---|---|---|---|---|
| `EV-REF-01` | `https://www.alibaba.com/robots.txt` (`HTTP 200`) | **Observed** | Disallows `/buy/`, `/memberhome/`, `/minisite/`, `/corporations/`, `/buyers/`, `/trade/`, `/member/*/contactinfo.html`, `/buyofferdetail/`, `/search/buyeroffers/`. Permits `/product-detail/`, `/showroom/`, `/catalog/*?`. | AGROVERSE enforces strict public vs private boundaries via RBAC + PostgreSQL RLS + `CompanyPublicOut` projection. |
| `EV-REF-02` | `https://www.alibaba.com/` (`HTTP 200`, `186,216` bytes) | **Observed** | Public landing exposes: unified search (`Products` / `Suppliers`), top-level category navigation (incl. `Agriculture, Food & Beverage`), MOQ indicators, Verified supplier cues, and RFQ entry points. | AGROVERSE implements an original `#0a0f1e` / `#141d2e` / `#00d084` / `#f59e0b` agriculture-only UI with 10 ag categories, HS filtering, and public RFQ/product/company views. |
| `EV-REF-03` | `https://www.alibaba.com/` (Clean-room gap) | **Observed Limitation** | Authenticated supplier/buyer contact pages, RFQ response flows, and order screens are behind login/robots disallow. | **Inferred** standard B2B trade lifecycle (RFQ -> Quote -> Negotiation -> Agreed Order -> Shipment/Doc Status) documented independently in `docs/ARCHITECTURE.md` without payments/escrow. |
| `EV-REF-04` | `https://api.github.com/orgs/alibaba/repos` (`docs/craft_anything_evidence/github_alibaba_repos.json`) | **Observed** | Inspected top 20 updated repos: `MIT` (`ice`, `page-agent`, `lumenx`), `Apache-2.0` (`nacos`, `fastjson2`, `MNN`, `druid`, `open-code-review`, `spring-ai-alibaba`), `NOASSERTION` (`UnifiedModel`). | Recorded license suitability; none imported since Next.js/FastAPI/PostgreSQL standard open-source stack covers all requirements cleanly. |
| `EV-REF-05` | Clean-room browser inspection of public `https://www.alibaba.com/` (Board `#15`, `2026-12-08`, no CAPTCHA/anti-bot gate) | **Observed** | Public flows observed: homepage (`Products`/`Suppliers`/`AI Mode` tabs, category mega-menu, RFQ shortcut); Product search (horizontal attribute + trust/MOQ/certification pills + `More filters` drawer, card with price range/MOQ/unit/tenure/country/response-time); Supplier search (left facet sidebar + supplier scorecard + capability checkboxes); Product detail (breadcrumbs, gallery, sticky tiered volume pricing + customization + Send Inquiry login modal); Supplier TrustPass profile; and RFQ form (`rfqForm.htm` allows drafting before email confirmation). | AGROVERSE AI implements clean original equivalents for homepage, product/supplier search, product details, public company profiles, and draft-first RFQ workflows. |
| `EV-REF-06` | Clean-room browser inspection of public `https://www.alibaba.com/` — Agriculture UX Friction Analysis (Board `#15`) | **Observed** | Identified cross-industry pollution (CE/RoHS/packaging vendors ranking in rice search), unit mismatch (`kg` vs `metric ton` pricing distortions), misconfigured crop attributes, and login-wall/i18n bugs. | AGROVERSE AI eliminates this clutter with server-enforced agri-only categories (`422` rejection), agri-native certifications (`Phytosanitary`, `HACCP`, `ISO 22000`, `Organic`, `FSSAI/APEDA`), normalized units (`kg`/`MT`/`FCL`), and structured crop specs (`moisture %`, `broken %`, `crop year`, `Incoterms`). |

---

## 4. Authorized Data & Infrastructure Probes (`EV-DATA-*`)

| Evidence ID | Endpoint / Target | Observed Result (`2026-12-08`) | Provenance / Reliability Classification |
|---|---|---|---|
| `EV-DATA-01` | `https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=699&period=2023&cmdCode=1006&flowCode=X&maxRecords=2` | `HTTP 200 OK`; returned 163 India Rice (HS `1006`) 2023 export rows (`elapsedTime: 2.23 secs`). | **Live Public Preview API (No Key)** — capped at 500 records/call, rate-limited, aggregate stats only. |
| `EV-DATA-02` | `https://bulks-faostat.fao.org/production/Trade_CropsLivestock_E_All_Data_(Normalized).zip` | `HTTP 200 OK` (`273,514,210` bytes, `Last-Modified: 2026-07-24`). | **Live Bulk Download** — reliable for batch ingestion; live API (`fenixservices`) returned `HTTP 521` and `faostatservices` returned `HTTP 401`. |
| `EV-DATA-03` | `https://apeda.gov.in/` & `https://agriexchange.apeda.gov.in/` | `HTTP 200 OK` on both; strict CSP (`frame-ancestors 'none'`). | **Public Portal** — no open unauthenticated JSON REST API; manual CSV/report import + manual e-RCMC evidence review. |
| `EV-DATA-04` | `https://www.dgft.gov.in/` | `HTTP 200 OK` behind CloudFront. | **Public Portal** — IEC verification requires official API onboarding or manual reviewer evidence verification. |

---

## 5. Open Unknowns & External Dependencies

| Unknown ID | Question / Gap | Impact | Resolution / Safe Local Fallback |
|---|---|---|---|
| `UNK-01` | Whether institutional API credentials for DGFT IEC / APEDA e-RCMC (e.g., via API Setu) will be granted to the operating entity. | Live automated registry lookup is unavailable locally. | Implemented `verification_records` + `verification_evidence` private upload + moderator manual review workflow with source URL, date, scope, and reviewer ID. |
| `UNK-02` | Exact commercial/production rate-limit quota on authenticated UN Comtrade (`comtradeplus.un.org`) subscription key. | High-frequency live sync could throttle without a subscription key. | Default to conservative public preview fetches + local PostgreSQL `trade_observations` cache + CSV/JSON manual import. |
| `UNK-03` | Interactive browser capture via `craft-anything-cli web-site-open` blocked by `consent_required` in CLI mode. | Craft Anything CLI browser capture not run; resolved via separate clean-room browser inspection (`EV-REF-05`, `EV-REF-06`). | Live clean-room browser flows documented from Board `#15`; Playwright screenshots of AGROVERSE AI itself will be captured by `@qa` at 375/768/1440 px. |
| `UNK-04` | Resend verified sending domain, Cloudflare Turnstile site/secret keys, and production TLS/DNS host. | Real outbound emails, live Turnstile widget, and public HTTPS cannot run in local offline mode. | Local test email inbox adapter, configurable `TurnstileVerifier` test/disabled adapter, and Docker/local PostgreSQL 16 setup. |
