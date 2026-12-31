# AGROVERSE AI — Final Production Readiness Verdict

> **Date:** 2026-12-30 UTC  
> **Branch:** `development/agroverse-core-hardening` (based on `8d5309b4eaa6d745d28c691caa9db96135f09579`)  
> **Alembic Head:** `l6f7a8b9c0d1 (head)`

## Verdicts by Environment

| Environment | Verdict | Basis |
|---|---|---|
| **Local Engineering & Isolated PG** | **GO (with known gaps)** | All P0 code fixes implemented (`SEC-01`, `JOB-01/02`, `DATA-01`, `DEM-01`, `CRM-01`, `REL-01`). `ruff check app tests` passes cleanly. Full backend suite ran **`1311 passed, 4 failed, 13 skipped`** (all 4 failures due to stale `EXPECTED_SCHEMA_REVISION = "k5e6f7a8b9c0"` in `health.py`); after updating to `l6f7a8b9c0d1` and isolating UK/EU TED errors in `/demand/refresh`, re-run of 8 targeted test files passed **`69/69`**. `18/18` mobile tests pass; 6/6 keyless public APIs return HTTP 200. |
| **CI Pipeline** | **BLOCKED ON MYPY BASELINE** | `.github/workflows/ci.yml` includes `mobile-ci` and explicit `NO_DEPLOY` gates; `android-eas.yml` blocks cleartext HTTP. However, full `scripts/check_backend_types.py` reports **`204 errors, 22 beyond the baseline`** (all 22 in prior dirty/untracked files outside this hardening round), which will fail the CI `mypy` job until fixed. |
| **Staging Deployment** | **NO-GO (BLOCKED)** | No remote HTTPS host, credentials, or backup/restore drill executed. `docker`, `psql`, and `pg_isready` are absent on local PATH. Follow `docs/DEPLOYMENT_RUNBOOK.md`. |
| **Android Signed APK / Device** | **NO-GO (BLOCKED)** | `EXPO_TOKEN`, `eas` CLI, and physical/emulator Android device are unavailable. |
| **Public Production** | **NO-GO** | Requires clearing the 22 `mypy` baseline regressions, verified remote staging deployment, backup/restore drill, full backend + Playwright regression run, and explicit operator authorization. |

## Open External Blockers

1. **Mypy Baseline Regressions (22 new errors):** Resolve the 22 errors beyond `backend/mypy-baseline.json` in `app/api/ask.py`, `app/services/ai_providers.py`, `app/services/ask_quality.py`, `app/services/company_intel/adapters.py`, `app/services/company_intel/overture_provider.py`, `app/services/company_intel/procurement_providers.py`, `app/trade_ai/agent_handlers.py`, `app/trade_ai/ask/native_math.py`, `app/trade_ai/ask/orchestrator.py`, and `app/trade_ai/ask/sourcing_sources.py` before expecting green CI.
2. **Remote Staging Host & Secrets:** Operator must provision an HTTPS host with Docker Compose + PostgreSQL (admin & runtime roles) and execute the backup/migrate/smoke/rollback drill in `docs/DEPLOYMENT_RUNBOOK.md`.
3. **Android Build & Device Verification:** Operator must supply `EXPO_TOKEN` + `https://` `EXPO_PUBLIC_API_ORIGIN`, run `android-eas.yml`, verify build signature, and smoke-test on a real Android device (or labeled emulator).
4. **Full Post-Fix Regression & Unexecuted Scenarios:** Re-run full 1,328-test backend pytest suite after the `EXPECTED_SCHEMA_REVISION` fix, plus frontend build + Playwright E2E and T02/T08/T11/T12 live staging scenarios before promoting beyond staging.
5. **Live Outreach Approval:** Keep outreach disabled / dry-run only until consent, suppression, and controlled test inbox checks are authorized.

## Free-First Cost & Quota Note

- **External Data Subscriptions:** `$0/month` (verified live against keyless GLEIF, SEC EDGAR, Wikidata, World Bank, UK Contracts Finder OCDS, and EU TED API v3).
- **Optional Paid Providers:** Companies House, MCA, OpenCorporates, APEDA, and paid UN Comtrade remain disabled until operator-authorized keys are provided.
- **Infrastructure:** Hosting, domain, TLS, backups, compute, and Play Store / EAS distribution costs depend on operator's chosen provider. No paid service was provisioned.
