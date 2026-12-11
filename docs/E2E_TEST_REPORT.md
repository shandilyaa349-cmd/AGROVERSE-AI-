# End-to-end browser report — 2026-12-12

Command executed from `tests/e2e` against local ports 8001/3001 with synthetic demo fixtures:

```powershell
npm test -- --reporter=line
```

Result: **20 passed, 0 failed**, 1 worker, 1.3 minutes.

Coverage includes auth/onboarding/recovery, public branding/catalog, product filters and CSV, agriculture-only enforcement, RFQ→quote→inquiry→order workflow, RBAC, verification upload privacy, deterministic trade AI/outreach approval, PWA/offline/404, privacy export/deletion, authenticated workspace routes, responsive screenshots, ASK responsive UI, ASK async job/SSE/datasets/monitors, SSRF/tenant isolation, and integration catalog defaults.

Evidence is retained locally under `tests/e2e/screenshots` and failure artifacts under `tests/e2e/test-results` when generated. These are synthetic/local evidence, not production screenshots.
