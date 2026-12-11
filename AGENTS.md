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
