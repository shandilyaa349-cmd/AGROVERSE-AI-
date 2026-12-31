# AGROVERSE AI — ASK AI Implementation Report

**Date:** 2027-01-01  
**Branch:** `development/agroverse-core-hardening`  
**Stack:** Next.js 16.5.1 · TypeScript · FastAPI · PostgreSQL 16 (`m7a8b9c0d1e2`) · Ollama (`qwen2.5:3b`)

## 1. Architecture Summary

- **Dual Execution Lane:** Simple conversational `Auto` turns stream directly over FastAPI SSE (`POST /api/ask/conversations/{id}/stream`) using local Ollama `stream: true`. Complex research, attachments, URL fetches, and public lead discovery remain on the durable `ask_worker.py` + `ask_dispatch.py` background queue.
- **No Duplicate Frameworks:** Per our audited ADR ([langchain_evaluation_and_adr.md](file:///C:/Users/shand/.gemini/antigravity/brain/eaed8745-cec6-420c-83f7-fb71208e2573/langchain_evaluation_and_adr.md)), neither `langchain` nor `langgraph` was added. Step-level checkpointing uses `ResearchJob.result_summary["checkpoints"]`.

## 2. Key Files Created & Modified

### New Backend Modules
- `backend/app/trade_ai/ask/model_router.py` — Hardware-, task-, language-, and performance-aware local-first model router with RAM headroom guard and optional cloud provider status.
- `backend/app/trade_ai/ask/research_verification.py` — Search intent classifier, domain-based source credibility scorer, strict numeric-boundary claim verifier, same-unit evidence comparator, and safe epistemic Markdown report formatter.
- `backend/app/trade_ai/ask/research_checkpoints.py` — Zero-dependency step checkpoint helper (`32` steps max, `128 KB`/step cap, merge-safe finalization).
- `backend/app/services/ask_document_ocr.py` — Feature-flagged local OCR (Tesseract / RapidOCR), decompression-bomb protection, opt-in local vision hook, and 5-type agricultural trade document classifier.
- `backend/alembic/versions/m7a8b9c0d1e2_force_rls_intel_tables.py` — Forward migration applying `FORCE ROW LEVEL SECURITY` to `intel_provider_runs` and `intel_demand_signals`.

### Modified Backend Files
- `backend/app/trade_ai/ask/ollama_client.py` — Added `chat_stream()` with local URL validation, remote-model rejection, mid-stream error handling, wall-clock cap, and token-count validation.
- `backend/app/api/ask.py` — Added `POST /conversations/{id}/stream` (fast-lane SSE, `client_request_id` SHA-256 advisory lock + `with_for_update()`, `reuse_user_message_id`, `GeneratorExit` disconnect handling), `PATCH /messages/{id}` (job-bound `409` guard), `POST /conversations/{id}/branch` (monotonic timestamps), and `GET /models/route-preview`.
- `backend/app/services/workspace_policy.py` — Registered all new ASK routes in `ASK_ROUTES`.
- `backend/app/security/rate_limit.py` — Mapped `POST /api/ask/conversations/{id}/stream` to the `ai_job` rate-limit bucket.
- `backend/app/services/browser_sessions.py` — Safe `{301, 302, 303, 307, 308}` redirects with per-hop SSRF + scope checks, cross-origin `referer`/`origin` stripping, bounded multi-member `gzip` & raw `deflate`.
- `backend/app/services/ask_documents.py` — DOCX `<w:tbl>` Markdown tables (max row width), newline-preserving `chunk_extracted_pages()`, bounded PDF OCR loop, image extraction branch.
- `backend/app/services/ask_embeddings.py` — Added policy-guarded `get_rag_retrieval_status()` with dimension-mismatch detection.
- `backend/app/services/ask_store.py` — Merged `result_summary` via `merge_preserving_checkpoints()` at finalization.
- `backend/app/trade_ai/ask/providers.py` & `schemas.py` — Auto `search_intent`, trailing-dot domain normalization, SearXNG SSRF checks, sort-before-limit ranking, explicit `search_status`, UK Companies House `registration_id` validation.

### Frontend Files
- `frontend/src/components/ask/AskVoiceControls.tsx` (new) — `AskVoiceInputButton` (Web Speech API) & `AskSpeakButton` (`speechSynthesis` with shared active-owner tracking).
- `frontend/src/lib/ask-api.ts` — `streamFastChat()`, `editAskMessage()`, `branchAskConversation()`, EOF truncation detection, typed retryable errors.
- `frontend/src/app/ask/page.tsx` — Fast-lane streaming, Stop Generation + DB sync, Copy, Edit & Resend, Regenerate/Retry, Branch, Export `.md`, global `ThemePicker`, voice input/TTS, honest status strip.
- `frontend/src/components/ask/AskMessageContent.tsx` — Filtered `local_llm` from Sources card and suppressed feedback on `stream-*` temporary IDs.
- `frontend/src/app/ask/ask-workspace.module.css` — Fixed `--ink-muted` token, header flex-wrapping, and status strip styles.

## 3. Verification Summary (Real Runs)

- **Backend ASK Regression Suite (14 modules):** `191 passed in 152.92s` (0 failed, 0 skipped)
- **Backend Security & Reliability Suite (9 modules):** `147 passed in 96.25s` (0 failed, 0 skipped)
- **100-Scenario Acceptance Suite:** `100/100 passed`
- **Frontend ASK Unit Tests:** `10/10 passed`
- **Frontend `eslint` & `tsc --noEmit`:** `0 errors`
- **Backend `ruff check app tests`:** `0 errors`
- **Alembic:** Single head `m7a8b9c0d1e2 (head)` applied cleanly
- **Independent Audits:** 5 subagent audits completed across Phases 1–4, Model Router, ADR, Security, and Release Readiness; all critical/high findings fixed.
