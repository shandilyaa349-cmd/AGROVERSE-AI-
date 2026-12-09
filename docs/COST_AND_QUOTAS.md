# AGROVERSE AI — Cost Model, Free-Tier Limits & Hard Quotas

**Date Checked:** 2026-12-08  
**Owner:** Role 5 (Security & Reliability)  
**Scope:** Infrastructure & API cost estimation, provider limit verification, billing risks, and hard application quota enforcement (Check #25)

> **Policy Note:** Provider free tiers and limits documented below are verified against official provider pages/documentation on **2026-12-08** for planning purposes only. They are **not** guaranteed permanent capacity. AGROVERSE AI defaults to zero-cost local execution (local PostgreSQL 16, local object storage, local email inbox, deterministic/Ollama AI fallback, local Turnstile test mode) and requires explicit operator approval before attaching any paid billing method.

---

## 1. Traffic Assumptions (Normal vs. 10x Spike)

| Dimension | Normal Staging / Early Launch (Monthly) | 10x Traffic Spike Scenario (Monthly) |
|---|---|---|
| Active Organizations / Users | 50 orgs / 500 MAU | 500 orgs / 5,000 MAU |
| Public Catalog Searches & Views | 60,000 requests/mo (~2,000/day) | 600,000 requests/mo (~20,000/day) |
| Authenticated API Writes (RFQs, Quotes, Messages, Moderation) | 15,000 requests/mo | 150,000 requests/mo |
| Database Active Size (Tables + Indexes + Audit Logs) | ~45 MB | ~450 MB |
| Database Egress (API payloads + CSV exports) | ~0.8 GB/mo | ~8.0 GB/mo |
| Private Uploads (Verification PDFs/Images, avg 600 KB) | 250 uploads/mo (~150 MB stored) | 2,500 uploads/mo (~1.5 GB cumulative) |
| Object Storage Read Ops (Class B) / Write Ops (Class A) | ~2,000 reads / ~300 writes | ~20,000 reads / ~3,000 writes |
| Transactional Emails (Recovery, RFQ/Quote Alerts) | ~600 emails/mo (~20/day) | ~6,000 emails/mo (~200/day) |
| AI Trade Research / Matching Jobs | ~300 jobs/mo (~10/day; deterministic or local Ollama = $0) | ~3,000 jobs/mo (~100/day; ~3M tokens/mo if external LLM) |
| CI Runs (GitHub Actions on PRs/merges) | ~120 runs x 4 min = 480 Linux min/mo | ~300 runs x 5 min = 1,500 Linux min/mo |

---

## 2. Verified Provider Limits, Overage Behavior & Hard-Cap Matrix

| Component | Recommended Local Option ($0) | Optional Cloud Provider | Verified Free Tier / Plan Limits (Checked 2026-12-08) | Does Provider Hard-Stop or Bill Overages? | Source URL |
|---|---|---|---|---|---|
| **Relational DB** | Local PostgreSQL 16 (`D:\pgsql16` / Docker) | Supabase Free / Pro | **Free ($0):** 500 MB DB size, 5 GB egress/mo (+ 5 GB cached egress), 1 GB file storage, 50k MAU, shared CPU/500 MB RAM, max 2 active projects, **auto-pauses after 7 days of inactivity**. **Pro ($25/mo):** 8 GB disk, no inactivity pause. | Free plan pauses on 7-day inactivity & blocks above quota; Pro bills overages (spend cap opt-in available). | https://supabase.com/pricing<br>https://supabase.com/docs/guides/platform/manage-your-usage/egress<br>https://supabase.com/docs/guides/platform/backups |
| **Object Storage** | Local private dir (`backend/storage_data`) | Cloudflare R2 | **Free Tier/mo:** 10 GB-month Standard storage, 1M Class A ops (writes/lists), 10M Class B ops (reads), **$0 egress**. **Beyond Free:** $0.015/GB-mo Standard, $4.50/M Class A, $0.36/M Class B (rounded up to whole billing units). | **Bills overages** on payment method once free allowance is exceeded (does **not** auto-halt if card is on file). | https://developers.cloudflare.com/r2/pricing/ |
| **Bot Protection** | `TurnstileVerifier(mode="local_test")` | Cloudflare Turnstile | **Free ($0):** Unlimited challenge/verification requests, max 20 widgets/account, max 10 hostnames/widget, 7-day analytics. | Unlimited verification volume on Free; widget/hostname caps enforced at dashboard configuration time. | https://developers.cloudflare.com/turnstile/plans/<br>https://developers.cloudflare.com/turnstile/get-started/server-side-validation/ |
| **Web Hosting (Frontend)** | Local Next.js (`localhost:3000`) / Docker | Cloudflare Pages (or Node host) | **Pages Free:** Unlimited static requests/bandwidth, 500 builds/month, 1 concurrent build, 20,000 files/site, 25 MiB max file size. *(Note: Next.js SSR/API routes require compatible Node/Edge adapter or backend host).* | Build/file limits enforced hard on Free; dynamic SSR features may require Workers/Node hosting. | https://developers.cloudflare.com/pages/platform/limits/ |
| **Transactional Email** | Local file inbox (`./storage_data/email_inbox`) | Resend | **Free ($0):** 3,000 emails/month, **100 emails/day** (resets 00:00 UTC), 3 verified domains, 10 API req/sec. Both sent & inbound and each recipient count toward quota. | **Hard stop (`429 daily_quota_exceeded` / `monthly_quota_exceeded`)** on Free — no pay-as-you-go overages on Free; paid plans allow optional overages. | https://resend.com/pricing<br>https://resend.com/docs/api-reference/rate-limit |
| **CI/CD** | Local `pytest` / `playwright` / `npm run build` | GitHub Actions | **Public repo:** Free standard runners. **Private repo (GitHub Free):** $12/mo included compute (~2,000 standard 2-core Linux min @ $0.006/min overage; Windows $0.010/min), 500 MB artifact storage, 10 GB cache/repo. | Defaults to **$0 spending limit** on Free (blocks private runs/uploads once allowance runs out unless spending limit is raised). | https://docs.github.com/en/billing/concepts/product-billing/github-actions |
| **AI Inference** | Deterministic fallback + Local Ollama | OpenAI-compatible API | **Local:** $0 marginal API cost (hardware-bound). **External API:** Pay-per-token metered billing (e.g., ~$0.15–$2.50/M input tokens depending on model). | External providers bill per token up to account hard/soft monthly budget limits configured in provider console. | Local runtime (`ollama.exe`) |
| **Trade Data** | Bundled fixtures + manual CSV/JSON import | UN Comtrade / FAOSTAT / APEDA / DGFT | **UN Comtrade Public Preview:** 500 records/call, rate-limited (no key). **FAOSTAT Bulk ZIP:** ~261 MB compressed static S3 download (`fenixservices` API observed unstable HTTP 521 on 2026-12-08). **APEDA/DGFT:** Public web portals (manual review). | Rate-limited (`429`) on rapid polling; DGFT/Comtrade full APIs require credentials/approval. | https://www.fao.org/faostat/en/<br>https://apeda.gov.in/<br>https://www.dgft.gov.in/ |

---

## 3. Identified Billing & Reliability Risks (With Mitigations)

1. **Supabase Free Plan 7-Day Inactivity Pause & 5 GB Egress Spike:**
   - *Risk:* A staging or low-traffic instance pauses automatically after 7 days of no traffic, breaking demos; or unpaginated product/CSV downloads push egress past 5 GB/mo.
   - *Mitigation:* Enforce `?page_size<=100`, rate-limit `GET /products/export`, keep local Docker PostgreSQL as primary dev store, and budget Supabase Pro ($25/mo) before production launch.
2. **Cloudflare R2 Class A/B Billing Unit Rounding & Uncapped Card Overages:**
   - *Risk:* Cloudflare R2 bills overages automatically when a payment method is attached and rounds excess Class A/B ops up to the next million. An upload loop or unauthenticated file fetch could trigger surprise charges.
   - *Mitigation:* Hard per-tenant upload count (`daily_uploads=100`), storage byte cap (`storage_bytes=100 MB`), `MAX_UPLOAD_BYTES=10 MB`, short-lived authorized download tokens (never public buckets), and rate-limited `upload` bucket (`20 / 600s`).
3. **Resend Free Tier 100 Emails/Day Hard Stop (UTC Midnight):**
   - *Risk:* A 10x spike (200 emails/day) or outreach blast hits `429 daily_quota_exceeded` and drops password recovery emails.
   - *Mitigation:* Never allow bulk/unsolicited outreach sends (outreach is draft + explicit single manual approval only); cap per-tenant `daily_emails=50`; queue/prioritize auth recovery & order alerts; upgrade to Resend Pro ($20/mo) when daily transactional volume > 80/day.
4. **External AI Token Cost Runaway:**
   - *Risk:* Unbounded research jobs or prompt loops against a paid OpenAI-compatible key.
   - *Mitigation:* Default to deterministic fallback + local Ollama; enforce hard per-tenant `daily_ai_tokens`, `daily_ai_jobs`, and `MAX_CONCURRENT_AI_JOBS_PER_TENANT=3` before calling any LLM adapter; degrade gracefully to deterministic matching when quota or provider fails.
5. **GitHub Actions Artifact GB-Hour Accumulation:**
   - *Risk:* Large Playwright videos/traces retained for 90 days consume the 500 MB private-repo allowance.
   - *Mitigation:* Upload Playwright screenshots/reports **on failure only** with `retention-days: 7` in `.github/workflows/`.

---

## 4. Application-Level Hard Quotas & Owner Alert Simulation

Alerts alone do **not** stop runaway usage. AGROVERSE AI enforces **hard caps** atomically in `backend/app/security/quotas.py` (`TenantQuotaManager`) alongside database-persisted `org_quotas`:

| Metric | Default Hard Cap (Per Org) | Soft Owner Alert Threshold | Enforcement Behavior When Exceeded |
|---|---|---|---|
| `api_requests` | `5,000 / day` | `80%` (`4,000`) | HTTP `429 quota_exceeded` + `OwnerAlertEvent(severity="critical_cap_reached")` |
| `ai_tokens` | `100,000 / day` | `80%` (`80,000`) | HTTP `429 quota_exceeded`, zero partial token debit, fallback to deterministic mode |
| `ai_jobs` | `50 / day` | `80%` (`40`) | HTTP `429 quota_exceeded`; research job rejected before runner execution |
| `storage_bytes` | `100 MiB` (`104,857,600 B`) | `80%` (`80 MiB`) | HTTP `429 quota_exceeded`; upload rejected before disk/object write |
| `uploads` | `100 / day` | `80%` (`80`) | HTTP `429 quota_exceeded` |
| `emails` | `50 / day` | `80%` (`40`) | HTTP `429 quota_exceeded`; non-critical notifications stay in-app |

### Simulated Alert, Hard Cap & Recovery Verification
Verified in `backend/tests/test_security_controls.py::test_tenant_quota_hard_cap_owner_alerts_and_daily_rollover`:
1. Consuming 70/100 AI tokens records usage with 0 alerts.
2. Crossing 80% (85/100) emits a deduplicated `OwnerAlertEvent(severity="warning")`.
3. Requesting +10 when at 95/100 raises `QuotaExceededError`, emits `OwnerAlertEvent(severity="critical_cap_reached")`, and leaves usage unchanged at 95 (no partial charge).
4. Daily rollover resets daily counters (`ai_tokens`, `ai_jobs`, `uploads`, `api_requests`, `emails`) while preserving `storage_bytes` until files are deleted (`release_storage`).

---

## 5. Cost Summary Estimate

| Scenario | Local / Self-Hosted Stack | Managed Free-Tier Stack | Early Production Paid Baseline |
|---|---|---|---|
| **Monthly Infrastructure Cost** | **$0 / mo** (Docker / Local PG16 + Local Storage + Ollama) | **$0 / mo** (within Supabase Free, R2 Free, Turnstile Free, Resend Free, Public GH Actions; subject to 7-day Supabase pause & 100 emails/day cap) | **~$45–$65 / mo** (Supabase Pro $25 + Resend Pro $20 + R2 Free/low overage + VPS/App host ~$5–$20; Turnstile Free $0) |

---

## 6. V2.5 ASK Runtime, Local Inference & Optional Provider Quotas

### A. Local ASK Compute & Resource Budget ($0 External API Cost)
| Runtime Component | Local Cost | Host / Resource Limits Observed (`2026-12-08`) | Hard Application Caps (`ask_guards.py`) | Reference URL |
|---|---|---|---|---|
| **Ollama Local LLM** (`llama3.2:3b` default, `qwen3:4b` selectable) | **$0** | `llama3.2:3b` Q4_K_M uses ~2.57 GB RAM (~37.15s tool-call / ~7.02s JSON on CPU); `qwen3:4b` uses ~3.19 GB RAM (timed out at 120s on tool-calls on 7.82 GB host) | Max `3` concurrent ASK jobs/org; depth token caps (`quick=8k`, `standard=25k`, `deep=60k`); deterministic zero-key fallback if Ollama unavailable | https://docs.ollama.com/capabilities/tool-calling |
| **Playwright Chromium** (Local isolated browser sessions) | **$0** | ~150–400 MB RAM per active Chromium context; cached locally | Allowed timeouts `5|15|30|60` min only; max `2` concurrent browser sessions/org; automatic expiry teardown; SSRF-checked URLs | https://playwright.dev/python/docs/intro |
| **Private SearXNG JSON** (Optional Docker profile) | **$0** | Local container (~128–256 MB RAM); falls back to direct public HTTP + curated source registry if absent | Rate-limited per org (`ai_job` bucket); domain allow/block lists; result count capped | https://docs.searxng.org/dev/search_api.html |
| **Direct Fetch (`httpx` + `trafilatura`)** | **$0** | Bandwidth-bound | Max `10` URLs per fetch batch (`MAX_FETCH_URLS_PER_BATCH=10`), `5 MiB` max payload per document, SSRF IP/DNS blocklist | Local runtime |
| **Optional Cloud LLM / Search / Remote MCP** | Metered (disabled by default) | Disabled (`ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`, `ASK_MCP_CLIENT_ENABLED=false`, `ASK_MCP_SERVER_ENABLED=false`) | Hard per-job `max_estimated_cost_usd` (`$0.50` default) + `usage_records` tracking + explicit `integration_grants` budget caps | https://modelcontextprotocol.io/docs/2026-07-28/getting-started/intro |

### B. V2.5 ASK Billing & Abuse Risks
1. **Monitor Rule Polling Loops:** Unbounded 1-minute monitor schedules can hammer target government portals or trigger external search/LLM spend.
   - *Mitigation:* Enforce minimum cadence bounds, `expires_at` support, deduplicated `alert_dedupe_key` notifications, and per-tenant daily job caps.
2. **Zombie Chromium Browser Contexts:** Unclosed browser sessions can exhaust host RAM (especially on 8 GB hosts).
   - *Mitigation:* Hard cap of `2` concurrent browser sessions per org, strict `5|15|30|60` min expiry, and manual `POST /api/ask/browser/sessions/{id}/stop` teardown.
3. **Dataset Extraction & Cloud LLM Token Overruns:** Deep research across 30+ URLs with optional paid OpenAI-compatible keys can multiply token cost.
   - *Mitigation:* `AskBudgetTracker` enforces atomic step, URL, record, token, and `max_estimated_cost_usd` caps before each model/fetch call and persists partial verified results instead of retrying endlessly.
