# Performance and reliability report — 2026-12-12

- Next production build completed successfully; 23 application routes were generated.
- Browser E2E completed 20 tests in approximately 1.3 minutes on one worker.
- API and frontend routes rendered without uncaught page errors in the authenticated workspace check.
- Upload/fetch limits are enforced with streaming regression coverage.
- ASK background execution is durable/lease-based, but end-to-end latency depends on the scheduler interval and worker availability.

No production traffic, load test, external provider latency, or Cloudflare CPU/memory profile was measured. A real load test requires staging isolation and explicit limits.

## Local optimization review, 2026-12-15

### Changes

- ASK loads 50 messages and 50 conversations at a time. Older messages and conversations remain available. The thread scrolls independently and keeps the composer in view. Research tools and dialogs load on demand.
- Catalog cards and home category tiles use pre-sized WebP thumbnails. The PWA caches only allowlisted public static files, bounds the cache, and continues to the network if storage is unavailable.
- RLS settings are applied in one database round trip. Anonymous approved catalog responses have a bounded 15-second process-local cache. Commits invalidate it in that process. Authenticated responses and requests with credentials or cookies bypass it. Other processes may retain public listing details until expiry. Contact details are excluded from the cache and their current public opt-in is checked on each cache hit.
- The new migration adds a category and creation-time index and a stable message cursor index. Runtime and administrative connection pools have separate bounds and configurable timeouts. Hyperdrive and Worker runtimes retain NullPool.
- Request timings and job claim/execution timings are bounded in memory. Admins can inspect process-local aggregates and pool pressure at `/api/v1/admin/performance`. Existing request logs retain request IDs. Scheduler ticks log elapsed time and budget usage.

### API latency

Local loopback, 32 requests per endpoint, four concurrent clients. The baseline used the existing local server on port 8001. The new server ran on 8002 against the same local database. No migration was applied to that existing database. These small samples include cold cache requests and are sensitive to other local load.

| Endpoint | Before p50 / p95 ms | After p50 / p95 ms |
| --- | ---: | ---: |
| Health | 11.64 / 57.09 | 10.53 / 60.90 |
| Ready | 24.17 / 151.16 | 24.04 / 217.60 |
| Products, 20 per page | 101.55 / 577.07 | 15.93 / 350.21 |
| Companies, 20 per page | 86.22 / 97.29 | 27.96 / 105.54 |

The product and company medians improved. Readiness and company p95 increased in this run. Repeat under representative staging load before setting service-level objectives. Initial provisional local investigation thresholds are 350 ms catalog p95 and 300 ms readiness p95.

### PostgreSQL and jobs

Disposable loopback PostgreSQL, synthetic rows, `EXPLAIN ANALYZE BUFFERS`. The message case deliberately includes many identical timestamps to test the cursor tie-breaker.

| Query | Before ms | With index ms |
| --- | ---: | ---: |
| 50 newest messages among 30,000 | 4.310 | 0.090 |
| 20 newest approved rice products among 30,000 synthetic products | 8.084 | 0.113 |

The migration was tested through upgrade, downgrade and upgrade on the isolated database. Standard transactional index creation can block writes during the build. Schedule a maintenance window or validate a separate concurrent-index procedure on staging before release. The local pg8000 migration attempt with concurrent DDL failed.

Two workers claimed 12 synthetic jobs in 0.207 seconds. Claim p50 was 11.58 ms and p95 was 36.20 ms. An expired lease was reclaimed with a new token. This measures claim overhead only. It excludes provider execution and report generation. The staging cron configuration allows five jobs per five-minute tick, a theoretical ceiling of 60 starts per hour before execution time and failures. The local scheduler processes one job per interval.

### Browser and PWA

Production Next.js build, isolated synthetic account, real local APIs, Edge and Playwright. Layout checks covered 375, 390, 768, 1024 and 1440 pixels. The ASK test loaded older messages and exercised mobile navigation. Screenshots and metrics are in `artifacts/performance/real-browser.json` and `real-*.png`.

In the production-build synthetic history test, 390 px ASK CLS fell from 0.408 to 0.058 after the thread layout fix. The earlier and later LCP samples were 792 ms and 900 ms. Single runs vary and do not establish an LCP improvement. The final 390 px sample showed 199 KiB of transferred JavaScript on ASK. A separate throttled run uses 4x CPU, 150 ms latency and 1.6 Mbps download. Its results are in `throttled-browser.json`. Event timing samples are synthetic interaction checks, not field INP.

The earlier development-server browser baseline used incomplete protected-page fixtures. Its ASK and dashboard results are excluded from comparisons. Public-page development samples remain in `before.json` and `after.json`. There is no real-user field data or physical low-memory device measurement. The offline shell and saved dark theme passed the production-build PWA smoke test.

### Cloudflare and release checks

A clean local copy of the staging configuration and existing Python vendor directory passed Wrangler dry-run. Wrangler reported 93,230.84 KiB upload and 23,538.55 KiB gzip across 6,341 modules. The copy includes the full local vendor directory, which contains optional development packages. This is a package-size risk and may differ from a curated release bundle. No deployment or cloud resource changes were performed.

The staging configuration still contains placeholder Hyperdrive IDs. Validate actual runtime/admin bindings, private R2 access, TLS, Worker package compatibility and size limits, CPU/memory, cron recovery and queue capacity in an authorized isolated staging environment. Keep paid providers disabled for these checks. Verify cache invalidation across replicas and collect field LCP, INP and CLS before claiming the targets are met.

### Verification

- Full isolated backend suite passed 311 tests with 3 skipped before the final pool, pagination and cache safeguards. The final focused suite passed 12 tests, including cross-process contact withdrawal. Backend Ruff checks passed.
- Frontend lint, TypeScript, two auth tests and production build passed.
- Isolated migration upgrade, rollback and re-upgrade passed. Browser checks and the offline PWA smoke test passed.
- Reproduction scripts include `scripts/perf_local_database.py`, `scripts/perf_scheduler_local.py`, `scripts/run_isolated_qa.py`, `scripts/run_browser_qa.py`, `scripts/check_worker_dry_run.py` and the local Playwright benchmark scripts. Database scripts reject non-loopback hosts and use disposable databases.

### Files changed for this review

- Backend: `app/core/{config,database}.py`, `app/api/ask.py`, `app/api/v1/{admin,catalog}.py`, `app/models/{ask,marketplace}.py`, `app/security/middleware.py`, `app/services/{ask_dispatch,scheduler_tick,performance_metrics,public_catalog_cache}.py`, `alembic/versions/a7b8c9d0e1f2_ask_message_cursor.py` and `tests/test_performance_optimizations.py`.
- Frontend: `src/app/{page.tsx,globals.css,ask/page.tsx}`, `src/components/{CommodityImage,WorkspaceSidebar}.tsx`, `src/components/ask/AskSidebar.tsx`, `src/lib/{api,ask-api}.ts`, `public/sw.js` and `public/thumbs/`.
- Verification: `scripts/{perf_local_database,perf_scheduler_local,run_isolated_qa,run_browser_qa,check_worker_dry_run,optimize_catalog_images}.py`, `tests/e2e/perf-*.cjs`, `docs/PERFORMANCE_REPORT.md` and local `artifacts/performance/` outputs. Paths above are relative to their respective project directories.
