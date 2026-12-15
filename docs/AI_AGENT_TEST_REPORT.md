# AI agent and provider report — 2026-12-12

### 2026-12-15 QA checkpoint

New phone-size browser fixtures check that ASK lead review does not assume consent or commodity data and does not write a draft on open. A synthetic draft is requested only after explicit input. This does not validate live buyer discovery, TinyFish, Gmail delivery, or Ollama reasoning.

---

### 2026-12-14 verification

The local ASK worker completed durable zero-key jobs in the application browser suite. PDF evidence is preserved separately from the narrative and an unknown buyer expiry, legal identity or supplier capacity is not asserted. No live AI or research provider was used in this pass.

---

### 2026-12-13: sourced lead is not opted in

A synthetic ASK buyer prospect with a public email but no verified opt-in or known HS code remained visible and did not become an outreach draft. The corrected browser workflow passed. No AI provider, lead discovery service, email provider or live lead was contacted in this pass.

---

Status summary:

- Deterministic matching and zero-key research fallback: **LIVE locally**, covered by E2E and backend tests.
- ASK orchestration, durable job states, SSE replay, datasets, and monitors: **LIVE locally** when the scheduler/worker is running.
- Gemini/Groq/OpenAI-compatible calls: **NOT LIVE VERIFIED**; no keys were read or printed.
- Workers AI: **NOT VERIFIED**; no binding-backed inference was executed.
- Email generation/drafts: **LIVE locally**, but delivery remained dry-run/local and no email was sent.
- Long-running agent execution: requires `backend/app/ask_worker.py` or an equivalent production scheduler.

The application does not fabricate research when providers are unavailable; results are labeled deterministic/fallback or remain blocked.
