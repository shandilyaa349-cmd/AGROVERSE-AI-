# Test plan — 2026-12-12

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
