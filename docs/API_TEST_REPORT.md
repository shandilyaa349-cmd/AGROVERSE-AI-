# API test report — 2026-12-12

### 2026-12-15 QA checkpoint

The real local API and database regression checks two successful explicit fixture submissions, persisted values after browser reload, isolation for a private request, denial when signed out, and a supplier quote on the intentionally shared request. No endpoint semantics changed for existing API clients.

---

### 2026-12-14 verification

Local PostgreSQL + FastAPI retest: 252 passed, 3 skipped. The new PDF regression extracts date-stamped source labels, URI targets, wrapped links and explicit unknowns; the second organization receives 404. An external email provider was not contacted.

---

### 2026-12-13 scope update

[Exact staging push CI](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48980627743): 251 backend passed, 3 skipped (two hosted database checks and one live TinyFish check). Local Chromium intercepted all API calls for the new form test: ASK emitted no write; explicit form submission produced one draft POST and no approval/send call. This is browser request evidence, not a fresh live API or delivery retest.

---

The complete backend suite passed **164 tests**, with **2 skipped** tests. Ruff passed across `app` and `tests`.

Covered areas include health/readiness, auth and token rotation, catalog and agriculture-only validation, RFQ/quote/order workflows, tenant isolation, verification/storage limits, privacy, ASK jobs and SSE, trade intelligence, outreach approval, state transitions, rate limiting, production validation, and database transport policy.

The local API was started on `127.0.0.1:8001` after Alembic reported the local database at head. `/health`, `/ready`, `/api/v1/health`, and `/api/v1/ready` returned 200. No production API was contacted.

Warnings remain from Pydantic `schema_json` field shadowing and pytest/Starlette deprecations; they did not fail the suite.
