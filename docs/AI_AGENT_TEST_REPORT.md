# AI agent and provider report — 2026-12-12

Status summary:

- Deterministic matching and zero-key research fallback: **LIVE locally**, covered by E2E and backend tests.
- ASK orchestration, durable job states, SSE replay, datasets, and monitors: **LIVE locally** when the scheduler/worker is running.
- Gemini/Groq/OpenAI-compatible calls: **NOT LIVE VERIFIED**; no keys were read or printed.
- Workers AI: **NOT VERIFIED**; no binding-backed inference was executed.
- Email generation/drafts: **LIVE locally**, but delivery remained dry-run/local and no email was sent.
- Long-running agent execution: requires `backend/app/ask_worker.py` or an equivalent production scheduler.

The application does not fabricate research when providers are unavailable; results are labeled deterministic/fallback or remain blocked.
