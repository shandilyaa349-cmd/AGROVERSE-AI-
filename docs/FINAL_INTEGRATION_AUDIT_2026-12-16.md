# AGROVERSE AI final integration audit

Audit date 2026-12-16. All executed workflows used disposable local PostgreSQL databases, synthetic accounts and local email storage. No deployment, cloud changes, production access, paid provider calls, email delivery or payment activation was authorized or performed.

## Release decision

**Staging NO-GO. Production NO-GO.** Local evidence supports further isolated staging verification. Real staging infrastructure, secrets, authorization and live acceptance remain outstanding. Production requires a separate approval and operational verification.

## Evidence scope

LOCAL PASSED means the specified local checks passed. MOCK PASSED means a fixture or simulated integration was exercised. LIVE PASSED requires an authorized live-provider check and is not claimed in this audit. FAILED, BLOCKED and NOT TESTED identify gaps. Route smoke checks establish rendering and overflow behavior, not exhaustive interaction or accessibility certification.

| Area | Evidence | Scope and remaining work |
| --- | --- | --- |
| Homepage and navigation | LOCAL PASSED | Route rendering at 390 and 1440 pixels and responsive smoke checks. |
| ASK workspace | LOCAL PASSED | Conversation, document citations, PDF and follow-up in the synthetic buyer journey. Provider calls were disabled in the isolated run. |
| Buyer Finder | LOCAL PASSED | Search, filters, pagination and public card smoke checks. External buyer intent remains unverified. |
| Supplier Finder | LOCAL PASSED | Comparison, shortlist and CSV in the buyer journey. |
| RFQs and quotations | LOCAL PASSED | Synthetic creation, submission, comparison and acceptance. |
| Order management | LOCAL PASSED | Agreed order and manually recorded shipment milestone. Live logistics and payments are unavailable. |
| Trade Intelligence | LOCAL PASSED | Local trade-lane guidance and retry/empty states. Live official datasets remain unverified. |
| Authentication and onboarding | LOCAL PASSED | Registration, login, refresh, logout, recovery fixture and onboarding. |
| User dashboards | LOCAL PASSED | Authenticated route smoke and synthetic workspace data. |
| Design and accessibility | LOCAL PASSED | Responsive overflow, keyboard focus and theme smoke checks. Full WCAG audit NOT TESTED. |
| Security and privacy | LOCAL PASSED | Backend RLS and authorization tests, private evidence and cross-organization denial. Live environment permissions remain unverified. |
| Performance and caching | LOCAL PASSED | Local navigation and API samples, synthetic query plans and offline cache checks. Field metrics NOT TESTED. |
| RAG and documents | LOCAL PASSED | Synthetic upload, cited retrieval, follow-up and tenant denial. Live embedding provider NOT TESTED. |
| Persistent AI memory | LOCAL PASSED | Backend memory and isolation tests. Live provider behavior NOT TESTED. |
| Agents and MCP | MOCK PASSED | Permission, approval and disabled-provider tests. Live tool execution BLOCKED. |
| Company verification | LOCAL PASSED | Synthetic supplier evidence submission, moderator review and private access checks. |
| Admin dashboard | LOCAL PASSED | Authorized dashboard inspection and backend moderation and audit tests. |
| Mobile PWA | MOCK PASSED | Chromium emulation at 375, 390, 430 and 768 pixels, offline fallback, reconnect, worker update and sign-out. Native iOS and Android installation NOT TESTED. |
| Staging configuration | BLOCKED | Local template and both Worker dry-runs passed. Release inputs still contain placeholders. Live bindings and account limits remain unverified. |
| SEO and launch readiness | LOCAL PASSED | Public metadata tests, private indexing restrictions and local build. Public indexing and launch approvals NOT TESTED. |

## Integration changes

- Unified authenticated ASK report, dataset and document downloads through the existing API client so refresh, request IDs, timeouts and errors are consistent. Streaming remains separate.
- Removed the extra initial browser navigation during research extraction. Added regression coverage for deferred navigation and offline public-web retrieval.
- Enforced the research time budget between provider operations. In-flight provider calls retain their own timeouts, so this is a cooperative limit.
- Added an explicit public-web switch for isolated browser tests. The staging offline setting also disables public retrieval. The normal default preserves existing public research behavior.
- Added a synthetic supplier journey and a route, theme and timing audit. The buyer journey already covered sourcing through an agreed order.
- Updated the performance harness to seed the current schema and use a configurable output location. No experimental indexes were added to application migrations.
- Made PWA artifact and frontend dry-run build paths configurable. Increased the local Worker dry-run timeout for slow packaging hosts.

The marketplace, CRM outreach and ASK outreach endpoints serve different workflows. Their data models were retained. No database models or user records were deleted.

## Local verification

| Check | Result |
| --- | --- |
| Frontend lint, TypeScript, auth and SEO tests, production build | LOCAL PASSED, 5 unit tests and successful Next build |
| Ruff | LOCAL PASSED |
| Alembic migration downgrade and upgrade, runtime role | LOCAL PASSED, runtime non-superuser and NOBYPASSRLS |
| Backend pytest | LOCAL PASSED, final run 358 passed, 3 skipped, 10 warnings. The initial run had 356 passes and 3 skips. |
| ASK regression and engine tests | LOCAL PASSED, 29 passed, including the four new regression tests. Focused rerun covered the final time-budget changes. |
| Playwright | LOCAL PASSED, 39 passed in the updated isolated run. The initial run had 38 passes and one slow ASK job failure. |
| PWA smoke | MOCK PASSED, Chromium emulation, offline, reconnect, update and logout |
| Vinext build and frontend Wrangler dry-run | LOCAL PASSED, 2903.15 KiB upload and 663.76 KiB gzip |
| Backend Wrangler dry-run | LOCAL PASSED after increasing the timeout. Upload 93,138.27 KiB, 23,451.77 KiB gzip. Confirm the target account's limits before deployment. |
| Staging template and release-input validation | Template LOCAL PASSED. Release inputs BLOCKED by placeholder origins, Hyperdrive IDs and Turnstile key. |

The first browser run exposed an ASK job still running after 60 seconds. The isolated browser runner now disables public web retrieval and uses local fixtures. Research browser sessions also avoid a redundant navigation. Live public research latency remains NOT TESTED. Backend Ruff passed for application code, tests and the changed scripts. A broader scan of all scripts also reported three unused imports in the pre-existing wheat-report script, which was left unchanged.

## Verification commands

Run these with the local backend virtual environment and loopback PostgreSQL configured. The isolated runner creates and removes a random QA database. Browser and build environment settings are described in the runner scripts.

```text
python scripts/run_isolated_qa.py -m pytest -q
python scripts/run_isolated_qa.py -m pytest -q tests/test_final_ask_recovery.py tests/test_ask_engine.py
python scripts/run_isolated_qa.py ../scripts/check_release_migrations.py
python scripts/run_isolated_qa.py ../scripts/run_release_acceptance.py
python scripts/run_release_pwa.py
ruff check backend/app backend/tests
python scripts/check_staging_config.py
python scripts/check_staging_config.py --release
```

Frontend verification used ESLint, TypeScript, the auth and SEO test suite, and the Next production build. The Vinext build and Wrangler dry-runs used local build artifacts. The Worker check requires `WRANGLER_JS` to point to the local Wrangler CLI. No deployment command was run without `--dry-run`.

## Changed files

- ASK backend and configuration in `backend/app/api/ask.py`, `backend/app/core/config.py`, `backend/app/security/ask_guards.py`, `backend/app/services/browser_sessions.py`, and `backend/app/trade_ai/ask/orchestrator.py`. Regression tests are in `backend/tests/test_final_ask_recovery.py`.
- Shared API downloads in `frontend/src/app/ask/page.tsx`, `frontend/src/components/ask/AskResultsPane.tsx`, and `frontend/src/components/ask/AskAgentInsights.tsx`.
- Local verification scripts in `scripts/run_isolated_qa.py`, `scripts/run_release_acceptance.py`, `scripts/run_release_pwa.py`, `scripts/check_release_migrations.py`, `scripts/check_frontend_dry_run.py`, `scripts/check_worker_dry_run.py`, and `scripts/perf_local_database.py`.
- Browser coverage in `tests/e2e/specs/12-supplier-journey.spec.ts` and `tests/e2e/specs/13-release-route-audit.spec.ts`.
- Release documentation in this report, `docs/RELEASE_GATES.md`, `docs/ENGINEERING_TASK_BOARD.md`, `docs/INTEGRATION_MATRIX.md`, and `docs/EXTERNAL_BLOCKERS.md`. Local settings examples and generated-artifact exclusions changed in `.env.example` and `.gitignore`.

## Performance measurements

The route audit measured single local Chromium navigations during concurrent test runs. These are lab observations and do not establish field Core Web Vitals or INP. In the updated run, mobile LCP was 412 ms for home, 396 ms for products, 180 ms for ASK and 640 ms for the dashboard. Desktop values were 264, 540, 536 and 288 ms respectively. Maximum observed CLS was 0.0581. The 24-request product API sample at concurrency four had p50 153 ms and p95 210 ms. Results varied between runs and do not establish a performance improvement.

The isolated PostgreSQL benchmark used 30,000 synthetic messages and 30,000 products. Additional experimental indexes changed execution time from 0.108 to 0.097 ms for messages and 0.084 to 0.119 ms for products. Existing indexes already serve these queries. No extra index was promoted. Query plans are in `frontend/.next/final-audit-metrics-20261216/query-plans.json`.

## Staging and production blockers

- Supply approved staging origins, a public Turnstile site key and server-side secrets without committing values.
- Provision isolated Neon staging, distinct runtime and migration roles, two Hyperdrive bindings and private R2 storage. Verify TLS, grants, RLS, pgvector and backup recovery.
- Authorize deployment separately, then verify Cron recovery, staging PWA, two-organization isolation and the complete synthetic trade journey.
- Verify live provider access, support ownership, approved policies, monitoring, rollback and incident response before considering production.
- No live logistics, payments, escrow or outreach delivery was enabled. External trade evidence and buyer intent require independent verification.

## Artifacts and limits

Mobile screenshots are in `tmp/final-audit-pwa-20261216/`. The local build copies and test tools are generated artifacts. Browser emulation does not cover native installation prompts or physical devices. No production data was inspected. No cloud resource was changed.
