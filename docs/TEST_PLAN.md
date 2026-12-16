# Test plan — 2026-12-12

### 2026-12-15 QA checkpoint

Added a real local browser/API/database buyer-request workflow check: incomplete form, missing audience, private save and reload, denial to other users, explicit supplier sharing, supplier quote and buyer reload. Added opt-in Android-size Chromium and iPhone-size Linux WebKit for two fixture-backed ASK and trade-guidance flows. Detailed totals are in [Production Readiness](PRODUCTION_READINESS.md).

---

### 2026-12-14 verification

The combined candidate passed 252 backend tests (3 opt-in hosted checks skipped), 23 Playwright cases, frontend lint/typecheck, 2 auth tests, production build, and lint of changed backend files. The backend and browser lanes used separate clean PostgreSQL 16.16 + pgvector fixtures; browser testing used the production Next.js bundle, FastAPI and the ASK worker. The new browser consent case intercepts the API with synthetic data.

---

### 2026-12-13 staging check

- Exact remote staging head: `cad90e4a67e17f54c55e716d50afe9e55a735233`. Its [push CI](https://github.com/shandilyaa349-cmd/AGROVERSE-AI-/actions/runs/48980627743) passed 251 backend tests (3 skipped) and 22 Chromium tests; the production release gate was skipped. Docker validation covered Compose configuration only; mypy did not execute.
- The new Playwright test in `08-ask-workspace.spec.ts` uses real Chromium and local Next.js with synthetic API responses. It reproduced the incorrect draft request before the fix and passed after. It also passed against a local production build. Lint, TypeScript, the two auth tests, and the 23-page build passed. This isolates the browser workflow; it does not test an email provider.
- The unpushed database contract adds positive, known-row checks and individual grants; earlier PostgreSQL 16.16 synthetic checks passed. Hosted database tests require opt-in configuration and were not run against Neon.

---

## Executed locally

| Area | Command/scope | Result |
|---|---|---|
| Backend | `pytest -q` | 164 passed, 2 skipped |
| Backend lint | `ruff check app tests` | Passed |
| Frontend lint | `npm run lint` | Passed |
| Auth unit tests | `npm run test:auth` | 2 passed |
| Frontend build | `npm run build` | Passed; 23 routes generated |
| Browser E2E | 20 Playwright tests, 9 specs | 20 passed |
| Targeted security/TLS | outreach tenant + database transport tests | 4 passed |

## Fixture policy

Tests use local PostgreSQL and clearly marked `is_demo=true` fixtures. They do not represent production evidence. No production database, external provider, real recipient, or live secret was used.

## Not executable safely in this run

Live Gemini/Groq/Workers AI, Ollama, TinyFish, MCP remote servers, Gmail/Resend delivery, Neon console schema verification, OCI execution, Docker Desktop integration, and Cloudflare deployment require provider access or external state. These are recorded as blocked/not tested, not passed.
