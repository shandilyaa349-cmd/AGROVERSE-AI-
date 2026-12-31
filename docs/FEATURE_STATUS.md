# AGROVERSE AI — Feature Status Matrix

> **Evidence Labels:** `VERIFIED LIVE` = tested against real upstream/runtime in this session; `TESTED LOCAL` = verified via automated local PostgreSQL/unit tests; `PARTIAL` = implemented with external gaps or unverified live path; `BLOCKED` = external credentials/infrastructure/device missing.

| Capability | Status | Evidence / Notes |
|---|---|---|
| Tenant isolation for `intel_provider_runs` | **TESTED LOCAL** | Migration `l6f7a8b9c0d1` + PostgreSQL RLS + `test_sec01_provider_runs_and_demand_signals_tenant_isolation` |
| Tenant isolation for `intel_demand_signals` | **TESTED LOCAL** | `visibility` (`public`/`private`/`quarantined`) + RLS + active/expired filtering verified |
| Durable PostgreSQL research queue | **TESTED LOCAL** | `intel_research_jobs` persistence, idempotency, cancel, retry, lease recovery, cross-tenant isolation |
| Shared discovery + Ollama synthesis pipeline | **TESTED LOCAL** | `agents.run_autonomous_pipeline` shared with `research_queue.py`; Ollama fallback honest when unreachable |
| Buyer evidence quality (no query-hint mutation) | **TESTED LOCAL** | `product` hint kept in `requested_commodities`; `entity_matching.py` & `store.py` block null-country merges |
| Email syntax/DNS/MX check (honest deliverability) | **TESTED LOCAL** | `deliverability_confirmed: False` always enforced |
| Active demand matching (`DEM-01`) | **TESTED LOCAL** | Matches non-expired public/private `IntelDemandSignal` rows; rejects expired & cross-tenant signals. `POST /demand/refresh` verified via `TestClient` (open/non-demo/caller-tenant RFQ filter + `uk_status`/`ted_status`/`ungm_status` propagation) |
| Macro trade stats vs company evidence | **TESTED LOCAL** | `agents.py` keeps UN Comtrade macro rows labeled `scope="macro_market_context"` / `company_specific=False`; only verified company-level trade/customs `EvidenceRef` sets `has_trade_evidence=True` |
| Readiness schema revision sync (`/ready`) | **TESTED LOCAL** | Fixed stale `EXPECTED_SCHEMA_REVISION` in `backend/app/api/v1/health.py` (`k5e6f7a8b9c0` -> `l6f7a8b9c0d1`) caught by full backend suite |
| Idempotent CRM save (`CRM-01`) | **IMPLEMENTED (MIGRATED)** | Unique constraint `(organization_id, source_intel_company_id)` applied; returns existing draft on repeat |
| Keyless GLEIF registry adapter | **VERIFIED LIVE** | HTTP 200, `status=verified`, 2 records, `1221.1 ms` |
| Keyless SEC EDGAR adapter | **VERIFIED LIVE** | HTTP 200, `status=verified`, 2 records, `858.0 ms` |
| Keyless Wikidata adapter | **VERIFIED LIVE** | HTTP 200, `status=unverified`, 2 records, `2743.4 ms` |
| Keyless World Bank macro trade adapter | **VERIFIED LIVE** | HTTP 200, `status=verified`, 2 rows, `334.2 ms` |
| Keyless UK Contracts Finder OCDS | **VERIFIED LIVE** | HTTP 200 (`fruit`), 2 notices, `2047.9 ms` |
| Keyless EU TED API v3 | **VERIFIED LIVE** | HTTP 200, 2 notices, `1676.4 ms` |
| UN Comtrade trade stats | **PARTIAL** | Hardcoded `"2023"` replaced with dynamic prior year; live call not executed in this session |
| Keyed registries (Companies House, MCA, OpenCorporates, APEDA) | **UNAVAILABLE (NO KEYS)** | Free-first; no paid API keys configured |
| Live outbound email sending | **DISABLED BY POLICY** | Draft-only / dry-run; zero live sends performed |
| Mobile TypeScript / ESLint / unit tests | **TESTED LOCAL** | `tsc --noEmit` 0 errors; ESLint 0 errors (9 warnings); 18/18 unit tests pass |
| Android signed APK/AAB build & device install | **BLOCKED (EXTERNAL)** | `eas` CLI, `EXPO_TOKEN`, and physical/emulator Android device unavailable |
| Remote HTTPS staging deployment & backup drill | **BLOCKED (EXTERNAL)** | No remote host/credentials; CI emits explicit `NO_DEPLOY` |
| Web Playwright E2E suite | **NOT RE-RUN** | Existing suite preserved; not re-executed in this session |
