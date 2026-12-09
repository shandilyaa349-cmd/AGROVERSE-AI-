# AGROVERSE AI — Frozen Requirements & Acceptance Traceability Matrix

**Baseline Source:** `C:\Users\shand\Downloads\AGROVERSE_AI_FINAL_FREEZE_REPORT.md`  
**Date:** 2026-12-09 | **Owner:** Role 1 (Research & Product)
**Branch:** `staging` | **HEAD:** `dc061c1` | **Working tree:** dirty with uncommitted implementation changes
**Rule:** Statuses below reflect the latest available local/staging evidence. They are not a production-release sign-off; unresolved QA failures and stale freeze evidence remain explicitly marked `PARTIAL`.

---

## 1. Core Functional & Scope Requirements

| Req ID | Requirement Summary | Owning Role(s) | Contract / Implementation Surface | Acceptance Test Criteria | Current Status |
|---|---|---|---|---|---|
| `REQ-01` | **Agriculture-only bulk trade scope** (10 canonical ag categories; non-ag excluded server-side) | Research, Backend, Frontend | `GET /api/v1/categories`, `POST /api/v1/products`, `POST /api/v1/rfqs` | Submitting electronics/apparel/disallowed HS code returns `422 NON_AGRICULTURAL_CATEGORY_NOT_ALLOWED`; valid ag categories persist and render. | `PASS (local evidence)` |
| `REQ-02` | **India-first suppliers, worldwide buyers; free core discovery/RFQs/messaging** (no compulsory membership) | Research, Backend, Frontend | `GET /api/v1/companies`, `GET /api/v1/products`, `/rfqs`, `/inquiries` | Anonymous users browse approved listings; registered buyers/suppliers create RFQs, quotes, and messages without paid tier gating. | `PASS (local evidence)` |
| `REQ-03` | **Original responsive web/PWA UI** (warm light palette: `#f7f6f1` canvas, `#fffefa` paper, `#254b35` primary, `#c18328` accent; zero Alibaba branding) | Frontend, QA | `frontend/`, `manifest.webmanifest`, service worker, 375/768/1440px layouts | Lighthouse/Playwright checks pass at 375, 768, 1440 px; manifest & SW present; zero Alibaba strings/assets. | `PASS (build); prior responsive evidence` |
| `REQ-04` | **Product search with all frozen filters + safe CSV shortlist export** | Backend, Frontend, Security | `GET /api/v1/products` (`q`, `category`, `origin_country`, `destination_country`, `hs_code`, `min_moq`, `max_moq`, `unit`, `availability`, `verification_status`), `GET /api/v1/products/export` | Filter combinations return accurate paginated matches; CSV export escapes formula prefixes (`=`, `+`, `-`, `@`) and excludes unapproved/private fields. | `PASS (fresh full-suite + E2E evidence)` |
| `REQ-05` | **Buyer & supplier onboarding, org membership, JWT auth & RBAC** | Backend, Security, Frontend | `/api/v1/auth/*`, `organizations`, `users`, `memberships`, `refresh_tokens`, `recovery_tokens` | Registration, login, refresh rotation, logout revocation, recovery, and role separation (`buyer`, `supplier`, `moderator`, `admin`) tested. | `PASS (targeted evidence)` |
| `REQ-06` | **Public vs private field projection & PostgreSQL RLS** | Backend, Security | `CompanyPublicOut`, PostgreSQL RLS policies on tenant tables | Cross-org RFQ/quote/message/lead/evidence access returns `403`; public company endpoints omit private contacts & docs. | `PASS (targeted evidence)` |
| `REQ-07` | **Trade workflow** (`RFQ -> matching -> quotation -> negotiation -> agreed order -> shipment/doc status`; NO fake payments/escrow/customs) | Backend, Trade-AI, Frontend | `/rfqs`, `/rfqs/{id}/matches`, `/quotes`, `/inquiries`, `/orders`, `/orders/{id}/shipments` | Full lifecycle succeeds end-to-end; UI & API display explicit disclaimer that payments/escrow/freight/customs are not live. | `PASS (targeted evidence)` |
| `REQ-08` | **Verification & private object storage** (IEC/DGFT, GSTIN, APEDA/e-RCMC; source, date, scope, reviewer, evidence) | Backend, Security, Frontend | `/verifications`, `/verifications/{id}/evidence`, `/files/download/{token}`, `/admin/moderation/verifications/{id}` | Upload validates MIME/magic/size; private file unreachable without valid short-lived owner/moderator token; moderation updates `verified` status with provenance. | `PASS (local storage/provider gate)` |
| `REQ-09` | **Authorized trade data adapters & zero-key AI fallback** (APEDA, DGFT, UN Comtrade, FAOSTAT; Ollama + OpenAI-compatible + deterministic fallback) | Trade-AI, Research | `/api/v1/trade-ai/sources`, `/observations`, `/match`, `/research-jobs` | Aggregate stats clearly separated from contacts; zero fabricated companies; core matching & research jobs work with zero API keys. | `PASS (local/fallback evidence)` |
| `REQ-10` | **User-controlled outreach drafts with manual approval gate** (no mass unsolicited emails or auto-calls) | Trade-AI, Frontend | `/api/v1/trade-ai/outreach-drafts`, `/approve` | Drafts start as `draft`; external send/export blocked until explicit human approval records `approved_by_user_id` and `approved_at`. | `PASS (targeted evidence)` |
| `REQ-11` | **Clearly labeled & isolated `is_demo` fixtures** | Backend, Frontend | `is_demo` column across catalog/RFQs/companies | Demo records carry `is_demo=true`, render `DEMO` badge in UI, and can be excluded via `include_demo=false`. | `PASS (production guard + fresh full-suite evidence)` |
| `REQ-12` | **In-app notifications, provider-gated transactional email, analytics & privacy/deletion** | Backend, Security, Frontend | `/notifications`, `/analytics/events`, `/privacy/requests`, `/privacy/export` | Local test-inbox captures development mail; production requires configured provider; analytics stores consent-only non-PII events; privacy export/deletion handles lawful trade retention. | `PASS (local/provider gate)` |
| `REQ-13` | **Strict UI/UX Freeze (Section 0)** — zero visual redesign of existing routes/tokens/components; `/ask` added cleanly | Frontend, QA | `frontend/src/`, `tests/e2e/screenshots/baseline-freeze/` | Pre/post visual comparison across 10 frozen routes at 375/768/1440 px passes with zero unexpected visual diffs. | `PARTIAL (freeze rerun required after current frontend edits)` |
| `REQ-14` | **One stable `/ask` workspace** (`Auto`, `Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets` + History/Schema/Vault/Profiles/Integrations) | Frontend, Backend, Trade-AI | `/ask`, `/api/ask/*`, `ask_conversations`, `ask_messages` | Single-route workspace preserves chat/job state across tool switches and page refresh; supports English, Hindi, Hinglish prompts. | `PASS (targeted/prior E2E evidence)` |
| `REQ-15` | **Local-first zero-key ASK runtime** (Ollama `/api/chat` + deterministic fallback + SearXNG/curated adapters + httpx/Trafilatura + Playwright Chromium) | Trade-AI, Backend | `backend/app/trade_ai/`, `research_jobs`, `research_tasks`, `agent_events` | Works cleanly with all external API keys unset; SSE `/api/ask/jobs/{id}/events` streams real progress with `Last-Event-ID` reconnect, cancel, and retry. | `PASS (targeted/prior E2E evidence)` |
| `REQ-16` | **Field-level evidence, registry checks & transparent lead scoring** (no synthetic companies/leads) | Trade-AI, Research | `discovered_companies`, `evidence_observations`, `contact_observations`, `registry_checks`, `lead_scores` | Every field stores source URL, `retrieved_at`, status (`verified`/`restricted_manual`/`stale`), and null reasons; active buyer requires dated open demand. | `PASS (targeted evidence)` |
| `REQ-17` | **Persistent Monitors & Schema-validated Datasets** (`CSV`/`XLSX`/`JSON` formula-safe export + approval-gated marketplace import) | Backend, Trade-AI, Frontend | `/api/ask/monitors*`, `/api/ask/datasets*`, `monitor_rules`, `dataset_definitions`, `dataset_rows` | Monitor detects controlled page diff, deduplicates alerts, supports pause/delete; Dataset validates schema, dedupes rows, exports cleanly. | `PASS (targeted evidence)` |
| `REQ-18` | **Permitted Browser sessions & encrypted Vault/Profiles** | Backend, Security, Frontend | `/api/ask/browser/*`, `/api/ask/vault*`, `browser_sessions`, `browser_profile_metadata` | Real Playwright preview with SSRF blocks, inactivity timeout teardown, and zero raw CDP/cookie/secret leakage to frontend. | `PASS (targeted evidence)` |
| `REQ-19` | **Optional Section 7 Plugins, Integrations & Bidirectional MCP** (all flags OFF by default) | Backend, Trade-AI, Security, Frontend | `/api/v1/integrations/*`, `integration_*` tables, MCP server (`ask_*` tools) & client | With flags OFF, reproduces baseline behavior; with flags ON, supports manifest validation, encrypted creds, health tests, rollback, and read-only MCP round trip. | `PASS (targeted evidence)` |
| `REQ-20` | **ASK Security, SSRF, Prompt Injection & Budget Caps** | Security, Backend, QA | `usage_records`, `approval_events`, SSRF guard, tenant RLS | Blocks localhost/private/metadata URLs (`169.254.169.254`), isolates two tenants across `/api/ask/*`, enforces job/token/record caps, redacts logs. | `PASS (targeted evidence)` |

## Current QA caveats

- The final local backend snapshot on 2026-12-09 recorded `94 passed, 11 warnings`; the final Playwright run recorded `20 passed`. See [`BUILD_REPORT.md`](../BUILD_REPORT.md) and [`FINAL_QA_2026-12-09.md`](FINAL_QA_2026-12-09.md) for timestamps.
- The UI-freeze requirement remains `PARTIAL` until the dirty frontend worktree is reviewed and the freeze gate reports no unexpected edits.
- `REQ-13` remains partial until the UI-freeze gate is rerun against the current frontend worktree.

---

## 2. Production Readiness 25-Check Ownership Mapping (Baseline for `docs/PRODUCTION_READINESS.md`)

| Check # | Check Name | Primary Owner(s) | Verification Target |
|---|---|---|---|
| `01` | AI-assisted development | Research + QA | Scoped diffs, secret-free commits, real test evidence (`BUILD_REPORT.md`) |
| `02` | Mobile framework | Frontend + QA | Installable PWA (`manifest.webmanifest`, SW) + 375px touch layout; native mobile marked `N/A` |
| `03` | Web interface | Frontend + Backend | Next.js UI + direct server-side RBAC denial tests on `/admin/*` |
| `04` | Source control | QA | Git `staging` branch, lockfiles, clean checkout build, no `.env`/secrets |
| `05` | Automated tests | QA (+ all) | Backend pytest + security tests + trade-ai tests + Playwright E2E |
| `06` | Authentication | Backend + Security | Invalid/expired/wrong-aud JWT, refresh rotation, logout revocation, recovery |
| `07` | Document database | Backend | Marked `N/A` (PostgreSQL 16 selected as single primary relational store) |
| `08` | Relational database | Backend | PostgreSQL 16 + Alembic migrations, indexes, constraints, transactional orders, RLS |
| `09` | Trusted backend | Backend + Security | FastAPI trusted execution, timeouts, controlled errors without secret leaks |
| `10` | Object storage | Backend + Security | Private quarantined storage, type/size checks, short-lived download tokens, cross-tenant denial |
| `11` | Static/web hosting | QA | Next.js production build + route/404/dynamic route verification (live public host `BLOCKED` locally) |
| `12` | Domain and DNS | QA | Local/staging URLs documented; live domain/DNS marked `BLOCKED` without approved domain |
| `13` | HTTPS | Security + QA | Secure headers/cookie flags configured; live TLS cert check `BLOCKED` without deployed host |
| `14` | Continuous delivery | QA | GitHub Actions workflow (lint, typecheck, pytest, build, E2E, secret scan) + failure gate proof |
| `15` | Secrets | Security | `.env.example`, `.gitignore`, secret scan on diff/repo/frontend bundles |
| `16` | Database/API permissions | Security + Backend | Two-org/two-user tenant separation, ID swapping, role escalation, RLS tests |
| `17` | Bot and abuse controls | Security | Rate limits, concurrency caps, Turnstile verifier adapter (missing/invalid/replayed) |
| `18` | Transactional email | Backend + QA | Email adapter (local test inbox + Resend interface), recovery & RFQ/quote notifications |
| `19` | Push notifications | Frontend + Backend | In-app notifications tested; external FCM push marked `N/A` (web PWA scope) |
| `20` | Crash and performance monitoring | Security + QA | Structured JSON logs, `X-Request-ID`, `/health`, `/ready`, PII/secret redaction |
| `21` | Analytics | Research + Frontend | Consent-aware aggregate journey events (`analytics_events`), zero PII |
| `22` | Backup and restore | Backend + QA | Isolated PG + object storage backup/restore rehearsal (`scripts/backup_restore.ps1`) |
| `23` | Privacy and deletion | Security | `docs/SECURITY_PRIVACY.md` + `/privacy/requests` + `/privacy/export` with lawful retention |
| `24` | Distribution | QA | Runnable web/PWA + Docker Compose; native store release `N/A` |
| `25` | Usage and spending controls | Security + QA | `docs/COST_AND_QUOTAS.md` + `org_quotas` hard caps + low-limit alert & recovery test |
