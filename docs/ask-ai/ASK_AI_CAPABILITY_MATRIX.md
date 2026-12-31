# AGROVERSE AI — ASK AI Capability Matrix

**Date:** 2027-01-01  
**Branch:** `development/agroverse-core-hardening`  
**Live Preview:** `http://localhost:3001/ask` (`task-526`)  
**Status Legend:** `VERIFIED` · `PARTIAL` · `BLOCKED` · `NOT IMPLEMENTED`

| # | Capability Area | Feature | Status | Evidence / Real Blocker |
|---|---|---|---|---|
| 1 | Phase 1 — Real-Time Chat | Genuine token-by-token LLM streaming (`stream: true`) | `VERIFIED` | `ollama_client.py:533-601`, live SSE TTFT `624.23 ms`, `35` tokens |
| 2 | Phase 1 — Real-Time Chat | FastAPI SSE fast execution lane (`POST /api/ask/conversations/{id}/stream`) | `VERIFIED` | `ask.py`, `test_ask_fast_chat.py` (real Ollama) |
| 3 | Phase 1 — Real-Time Chat | Background worker preserved for complex research | `VERIFIED` | `ask_worker.py` + `ask_dispatch.py` (`MAX_ATTEMPTS = 3`) |
| 4 | Phase 1 — Real-Time Chat | Conversation history & contextual follow-ups (last 10 turns) | `VERIFIED` | `ask.py` loads history strictly prior to active turn |
| 5 | Phase 1 — Real-Time Chat | Stop Generation with DB reconciliation | `VERIFIED` | `page.tsx` aborts `fetch()` + `GeneratorExit` clean handling |
| 6 | Phase 1 — Real-Time Chat | Edit & Resend (no duplicate user message) | `VERIFIED` | `PATCH /api/ask/messages/{id}` + `reuse_user_message_id` |
| 7 | Phase 1 — Real-Time Chat | Regenerate / Retry | `VERIFIED` | `page.tsx` re-streams with `reuse_user_message_id` |
| 8 | Phase 1 — Real-Time Chat | Copy message / Copy answer | `VERIFIED` | `AskMessageContent.tsx` + `page.tsx` |
| 9 | Phase 1 — Real-Time Chat | Conversation branching (monotonic timestamps) | `VERIFIED` | `POST /api/ask/conversations/{id}/branch` |
| 10 | Phase 1 — Real-Time Chat | Incremental Markdown, tables & partial fenced code blocks | `VERIFIED` | `ask-answer-blocks.ts`, `ask-answer-blocks.test.mjs` (4/4) |
| 11 | Phase 1 — Real-Time Chat | Idempotency (`client_request_id`, `409` duplicate rejection) | `VERIFIED` | SHA-256 advisory lock + `with_for_update()` |
| 12 | Phase 1 — Real-Time Chat | English, Hindi (Devanagari) & Hinglish support | `VERIFIED` | `detect_language_hint()` + prompt mirroring |
| 13 | Model Router | Local Ollama default (no auto-downloads) | `VERIFIED` | `model_router.py`, 8 installed models detected |
| 14 | Model Router | Detect `qwen2.5:1.5b`, `llama3.2:3b`, `qwen3:4b`, reasoning, vision, embedding | `VERIFIED` | `test_ask_model_router.py` (4/4) |
| 15 | Model Router | Hardware / RAM safety guard (blocks oversized models) | `VERIFIED` | `min(total*0.55, available)` with `1.3 GB` floor for `<=1.5B` |
| 16 | Model Router | Optional OpenAI / Gemini / Anthropic / Groq without paid plans | `PARTIAL` | Reported via `optional_cloud_status()`; live cloud keys not configured on this host |
| 17 | Phase 2 — Search & Research | Fix DuckDuckGo query corruption (no `"company"` on policy/price) | `VERIFIED` | `providers.py:409-425`, `test_ask_phase2_research.py` |
| 18 | Phase 2 — Search & Research | Intent-aware search (`regulation`, `trade_research`, `company_discovery`, `general`) | `VERIFIED` | `research_verification.py:classify_search_intent()` |
| 19 | Phase 2 — Search & Research | Local SearXNG optional free-first provider + SSRF URL check | `PARTIAL` | Code verified (`providers.py:518-588`); live SearXNG instance not running locally |
| 20 | Phase 2 — Search & Research | Official govt & agri trade databases (`SECTION_57_SOURCES`) | `VERIFIED` | `providers.py`, `search_status="curated_fallback"` |
| 21 | Phase 2 — Search & Research | Source credibility tiers & numeric claim verification | `VERIFIED` | `research_verification.py` (`all()` numeric boundaries, snippet uncertainty) |
| 22 | Phase 2 — Search & Research | Verified / Estimates / Unavailable epistemic report | `VERIFIED` | `format_epistemic_report()` with `javascript:` stripping |
| 23 | Phase 2 — Live Browser | Safe redirects (`301/302/303/307/308`) + SSRF per hop | `VERIFIED` | `browser_sessions.py`, `test_s03_ssrf_defenses.py`, `test_browser_isolation_expiry_focused.py` |
| 24 | Phase 2 — Live Browser | Bounded `gzip` (incl. multi-member) & raw `deflate` | `VERIFIED` | `browser_sessions.py:165-190` |
| 25 | Phase 2 — Live Browser | Brotli (`br`) decompression | `NOT IMPLEMENTED` | `brotli` package not installed on host (explicitly rejected cleanly) |
| 26 | Phase 3 — Docs & Vision | DOCX `<w:tbl>` Markdown table extraction (survives chunking) | `VERIFIED` | `ask_documents.py:127-146,255-266`, max row width |
| 27 | Phase 3 — Docs & Vision | XLSX, CSV (UTF-8-SIG Hindi) & TXT extraction | `VERIFIED` | `ask_documents.py`, `test_ask_documents.py` |
| 28 | Phase 3 — Docs & Vision | Scanned PDF OCR (Tesseract / RapidOCR behind flag) | `PARTIAL` | Code & flags verified (`ask_document_ocr.py`); `pytesseract`/`rapidocr-onnxruntime` binaries not installed locally (`BLOCKED` for live OCR execution) |
| 29 | Phase 3 — Docs & Vision | Image upload chunk indexing end-to-end | `PARTIAL` | `extract_document()` supports images; `ask.py:_index_private_ask_document()` still skips `image/*` |
| 30 | Phase 3 — Docs & Vision | Optional local multimodal vision (`ASK_VISION_ENABLED`) | `PARTIAL` | Guarded opt-in hook implemented; no local vision model (`llava`/`qwen2.5vl`) pulled on host |
| 31 | Phase 3 — Docs & Vision | Agricultural trade doc classification (5 types) | `VERIFIED` | `classify_trade_document()`, word-boundary regexes |
| 32 | Phase 3 — Hybrid RAG | Hybrid semantic + lexical ranking & dim-mismatch detection | `VERIFIED` | `ask_documents.py`, `ask_embeddings.py:get_rag_retrieval_status()` |
| 33 | Phase 3 — Hybrid RAG | Live PostgreSQL `pgvector` extension on host | `BLOCKED` | `pgvector` Python package not installed on local Windows host (`all-minilm` is 384-dim vs 768-dim schema) |
| 34 | Phase 4 — UX | Conversation sidebar, search history, New Chat, model selector, attachments | `VERIFIED` | Browser QA `dbbc217d` (`HTTP 200`, 0 console errors) |
| 35 | Phase 4 — UX | Export `.md` report (URL-validated) & PDF report | `VERIFIED` | `page.tsx:exportConversationMarkdown()`, `AskMessageContent.tsx` |
| 36 | Phase 4 — UX | Voice input (Web Speech API) & optional local TTS | `VERIFIED` | `AskVoiceControls.tsx` (`useSyncExternalStore`, `eslint` 0, `tsc` 0) |
| 37 | Phase 4 — UX | Global Light / Dark / System theme (`ThemePicker`) | `VERIFIED` | Reuses `ThemeProvider` (`page.tsx`) |
| 38 | Phase 4 — UX | Transparent provider & search availability strip | `VERIFIED` | `Ollama connected`, `Streaming: Ready`, `Search: Public/Registry fallback` |
| 39 | Checkpointing & ADR | Zero-dependency step-level checkpoint helper (no LangChain/LangGraph) | `VERIFIED` | `research_checkpoints.py`, `ask_store.py:808`, `test_ask_research_checkpoints.py` (2/2) |
| 40 | Security & Reliability | Tenant isolation, auth, vault, `FORCE RLS`, `ai_job` rate limit on `/stream` | `VERIFIED` | `m7a8b9c0d1e2`, `rate_limit.py:316`, `147/147` security tests |
| 41 | CI / Git Hygiene | Branch-wide mypy baseline (`scripts/check_backend_types.py`) | `BLOCKED` | 26 mypy errors beyond baseline (13 unrelated dirty files, 13 pre-existing ASK files) |
