# AGROVERSE AI engineering guidance

## Local audit and debugging

- Work only in `D:/AGO AI/Aggro-AI` and preserve unrelated dirty changes.
- Local PostgreSQL uses `127.0.0.1:5439`; the Docker/CI topology uses `5432`.
- Local API: `http://127.0.0.1:8001`; local frontend: `http://127.0.0.1:3001`.
- Use the isolated demo fixture password through `DEMO_SEED_PASSWORD` and `E2E_DEMO_PASSWORD`; never commit it.
- Run migrations before starting the API: `backend/.venv/Scripts/alembic.exe upgrade head`.
- Backend checks: `backend/.venv/Scripts/python.exe -m pytest -q` and `backend/.venv/Scripts/python.exe -m ruff check app tests`.
- Frontend checks: `npm run lint`, `npm run test:auth`, and `npm run build` from `frontend`.
- E2E checks run from `tests/e2e` with explicit `E2E_BACKEND_URL`, `E2E_FRONTEND_URL`, and `E2E_DEMO_PASSWORD`.

## Safety boundaries

- Use synthetic, clearly labeled fixtures for local tests.
- Do not access production data, deploy production, send real outreach, or enable outreach autopilot during debugging.
- Do not print tokens, API keys, database URLs, or email contents containing secrets.
- Treat provider integrations as unverified until a safe staging probe proves the live contract.

## Release continuation record — 2026-12-12

Starting verified staging HEAD for this pass: `93bc9527da72b8736e16fca8e36e6794047accd6`. Preserve all unrelated untracked/local artifacts; stage only reviewed source, tests, and the five consolidated release documents.

- Resend webhook now verifies Svix signatures on the exact raw request body, rejects invalid timestamps/signatures/secrets, and enforces a streaming `MAX_UPLOAD_BYTES` cap. Focused backend tests passed (19); independent security review found no remaining issue.
- Local Ollama is reachable on loopback. qwen3:4b generation and tool-call-shaped output plus nomic-embed-text embeddings succeeded locally. This is not staging-provider evidence.
- Vinext staging build completed locally (23 routes). No deployment was performed.
- Native PostgreSQL on 127.0.0.1:5439 supported the backend suite after recovery. Check pg_isready before testing. Keep pg_ctl logs outside the data directory on Windows.
- Cloudflare staging API Worker is absent, R2 is disabled, Hyperdrive IDs are placeholders, and the existing Pages project uses incompatible `.next` output. Neon staging branch status is unverified.
- No production DB, deploy, DNS, email, campaign, autopilot, or TinyFish paid request was touched.
- Resume from `docs/ENGINEERING_TASK_BOARD.md`, `docs/INTEGRATION_MATRIX.md`, `docs/RELEASE_GATES.md`, and `docs/EXTERNAL_BLOCKERS.md`; these are evidence/status documents, not permission to perform external actions.
