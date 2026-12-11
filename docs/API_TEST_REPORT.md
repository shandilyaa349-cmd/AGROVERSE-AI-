# API test report — 2026-12-12

The complete backend suite passed **164 tests**, with **2 skipped** tests. Ruff passed across `app` and `tests`.

Covered areas include health/readiness, auth and token rotation, catalog and agriculture-only validation, RFQ/quote/order workflows, tenant isolation, verification/storage limits, privacy, ASK jobs and SSE, trade intelligence, outreach approval, state transitions, rate limiting, production validation, and database transport policy.

The local API was started on `127.0.0.1:8001` after Alembic reported the local database at head. `/health`, `/ready`, `/api/v1/health`, and `/api/v1/ready` returned 200. No production API was contacted.

Warnings remain from Pydantic `schema_json` field shadowing and pytest/Starlette deprecations; they did not fail the suite.
