# Craft Anything & Clean-Room Public Inspection Log

**Date:** 2026-12-08  
**Mode:** Clean Room (`clean_room: true`, `analysis_mode: "clean-room"`)  
**Tool Binary:** `C:\Users\shand\.cargo\bin\craft-anything-cli.exe` (`craft-anything` v0.7.0)

---

## 1. Craft Anything CLI Checks

### A. `craft-anything-cli doctor`
- **Artifact:** `docs/craft_anything_evidence/doctor.json`
- **Observed Result:** `"healthy": true`
  - `binary`: ok (`C:\Users\shand\.cargo\bin\craft-anything-cli.exe`)
  - `registration:antigravity`: ok
  - `skill:C:\Users\shand\.gemini\config\skills`: ok
  - `engine:chromium`: ok (`C:\Program Files\Google\Chrome\Application\chrome.exe`)
  - `mcp:self-test`: ok (`protocol 2025-06-18, 31 tools listed`)
  - `ai:Ollama (local)`: ok (`answered in 168 ms`)

### B. `craft-anything-cli commands`
- **Artifact:** `docs/craft_anything_evidence/commands_raw.json`
- **Observed Result:** 334 commands enumerated across 17 toolsets (`adb`, `android`, `apple`, `application`, `browser`, `build`, `core`, `database`, `formats`, `frida`, `java`, `javascript`, `managed`, `native`, `projects`, `runtime`, `setup`).

### C. `craft-anything-cli core-session-show` & `web-site-open`
- `core-session-show` confirmed: `{"analysis_mode":"clean-room","clean_room":true,"server":{"name":"craft-anything","version":"0.7.0"}}`.
- `craft-anything-cli web-site-open --url "https://www.alibaba.com/" --signed-in false --width 1440 --height 900` returned:
  - `code: "consent_required"`, `message: "Open a website runs code or changes a device, so it needs your OK first."`
  - **Compliance Action:** Did NOT bypass or override `consent_required`; stopped browser execution via Craft Anything CLI and recorded the limitation.

---

## 2. Clean-Room HTTP Public Checks

1. **`https://www.alibaba.com/robots.txt`** (`HTTP 200 OK`):
   - Permits public browsing of `/product-detail/`, `/showroom/`, `/catalog/*?`.
   - Disallows `/buy/`, `/memberhome/`, `/minisite/`, `/corporations/`, `/buyers/`, `/trade/`, `/member/*/contactinfo.html`, `/buyofferdetail/`, `/search/buyeroffers/`.
2. **`https://www.alibaba.com/`** (`HTTP 200 OK`, `186,216` bytes):
   - No CAPTCHA or punish gate on the public landing page.
   - Observed high-level B2B marketplace concepts only (search bar for Products/Suppliers, category directory including `Agriculture, Food & Beverage`, MOQ labels, RFQ entry point, Verified Supplier cues). Raw HTML was analyzed in scratch and NOT retained in the repository.
3. **`https://api.github.com/orgs/alibaba/repos?per_page=20&sort=updated`** (`docs/craft_anything_evidence/github_alibaba_repos.json`):
   - Verified SPDX licenses (`MIT` on `ice`, `page-agent`, `lumenx`; `Apache-2.0` on `nacos`, `fastjson2`, `MNN`, `druid`, `open-code-review`; `NOASSERTION` on `UnifiedModel`). None are required for AGROVERSE AI's Python/Next.js/PostgreSQL stack.
4. **Trade Portals (`2026-12-08`):**
   - `https://apeda.gov.in/` -> `HTTP 200 OK`
   - `https://agriexchange.apeda.gov.in/` -> `HTTP 200 OK`
   - `https://www.dgft.gov.in/` -> `HTTP 200 OK`
   - `https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=699&period=2023&cmdCode=1006&flowCode=X&maxRecords=2` -> `HTTP 200 OK` (`count: 163`, JSON trade flow records for India HS 1006 Rice)
   - `https://fenixservices.fao.org/faostat/api/v1/en/definitions/domain` -> `HTTP 521` (Cloudflare origin down)
   - `https://faostatservices.fao.org/api/v1/en/definitions/domain` -> `HTTP 401 Unauthorized`
   - `https://bulks-faostat.fao.org/production/Trade_CropsLivestock_E_All_Data_(Normalized).zip` -> `HTTP 200 OK` (`273,514,210` bytes)

---

## 3. Clean-Room Live Browser Inspection Findings (Board `#15`, 2026-12-08)

Public pages on `https://www.alibaba.com/` loaded cleanly with **no CAPTCHA or anti-bot gate** during the coordinator's clean-room browser subagent inspection:
- **Public Marketplace Flows Observed:**
  - **Homepage:** `Products` / `Suppliers` / `AI Mode` tabs, category mega-menu, RFQ shortcut.
  - **Product Search:** Horizontal attribute + trust/MOQ/certification pills + `More filters` drawer; product cards showing price range, MOQ, unit, supplier tenure, country, and response time.
  - **Supplier Search:** Left facet sidebar, supplier scorecard, capability checkboxes.
  - **Product Detail:** Breadcrumbs, media gallery, sticky tiered volume pricing + customization panel, `Send Inquiry` login modal.
  - **Supplier Profile & RFQ:** TrustPass public verification cues; `rfqForm.htm` allowing RFQ drafting prior to email confirmation.
- **Observed Agriculture Friction & Clutter Eliminated in AGROVERSE AI:**
  - Cross-industry pollution (e.g., CE/RoHS/packaging vendors ranking in rice searches) -> eliminated via strict 10-category server-side agriculture-only allowlist & HS prefix enforcement.
  - Unit mismatch (`kg` vs `metric ton` pricing distortions) and misconfigured crop attributes -> mitigated via normalized bulk units (`kg`, `MT`, `FCL`), structured crop specs (`moisture %`, `broken %`, `crop year`, `Incoterms`), and agri-native certifications (`Phytosanitary`, `HACCP`, `ISO 22000`, `Organic`, `FSSAI/APEDA`).
  - Login-wall/i18n friction -> mitigated via clean public browsing of approved projections and clear unauthenticated vs authenticated boundaries.

---

## 4. V2.5 ASK & Official Sources Public Verification (2026-12-08)

- **Clean-Room Functional References (`HTTP 200 OK`):**
  - `https://www.tinyfish.ai/` (`robots.txt` disallows `/admin/`, `/private/`) & `https://docs.tinyfish.ai/` (`HTTP 200 OK`): mapped 7 functional tool concepts (`Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`) strictly as capability references; zero branding or private dashboards accessed.
  - `https://docs.ollama.com/capabilities/tool-calling` (`HTTP 200 OK`): confirmed `POST /api/chat` `tools` and `format` JSON Schema parameters.
  - `https://docs.searxng.org/dev/search_api.html` (`HTTP 200 OK`): confirmed `/search?q=...&format=json` query contract.
  - `https://modelcontextprotocol.io/` (`HTTP 200 OK`): confirmed bidirectional MCP protocol references.
- **Section 5.7 Candidate Sources HTTP Probes (`2026-12-08`):**
  - `HTTP 200 OK`: `gst.gov.in`, `farmerconnect.apeda.gov.in`, `foscos.fssai.gov.in`, `agmarknet.gov.in`, `trade.gov.in`, `data.gov.in`, `find-and-update.company-information.service.gov.uk`, `ec.europa.eu/taxation_customs/vies/`.
  - Restricted / Blocked / Timeout under automated UA: `trademap.org` (`HTTP 403`), `mca.gov.in` (`HTTP 000`), `enam.gov.in` (`HTTP 000`). Recorded honestly without circumvention.
