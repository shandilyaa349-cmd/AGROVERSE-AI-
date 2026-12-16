# ASK knowledge and memory review

## Implementation

- PostgreSQL selects up to 64 keyword candidates and 64 exact cosine-distance candidates per request, restricted to the attached document IDs and organization. Hybrid ranking combines the candidates. A model fingerprint prevents mixing incompatible embeddings.
- Citations identify the specific chunk and open its source preview. Follow-up references to a document reuse the previous attachment while it remains available.
- The document library exposes reindex and delete for authorized users. Uploads become ready after synchronous extraction and indexing. Failed uploads return an error without creating a ready record.
- Saved preferences are scoped to the user and organization. Users can edit, delete or disable their use. Memory is supplied separately from document evidence. ASK conversations and jobs are restricted to their creator.
- External generation and embeddings require explicit server authorization with `ASK_ALLOW_PAID_PROVIDERS=true`. ASK cloud generation additionally requires its integration flag and a non-local policy.

## Retrieval quality

The PostgreSQL regression test uses three synthetic commodity passages and three controlled query vectors. All three top-ranked passages matched the expected document. This measures candidate selection and ranking mechanics only. It does not measure the quality of a real embedding model. The test also verifies keyword fallback when the embedding provider fails.

Exact vector scans are limited to the explicitly attached documents. No approximate vector index was added. Evaluate a representative labeled corpus before changing the weighting or introducing an approximate index.

## Provider verification

The configured loopback Ollama `/api/tags` endpoint responded with HTTP 200 and listed `llama3.2:3b`. The configured default `nomic-embed-text` was absent from that list. A local generation/embedding probe timed out, so generation quality and 768-dimensional live embeddings remain unverified. No model was downloaded and no cloud inference was requested.

## Limitations

Existing documents without a matching embedding fingerprint use keyword search until reindexed. Document processing is synchronous and does not persist failed upload records. Deleting a document removes its searchable chunks and stored file. Previously generated conversations and explicitly saved reports can still contain excerpts. Validate live provider behavior, retrieval quality and migration permissions in authorized staging before release.

## Local verification

- Full backend suite on a disposable PostgreSQL database with pgvector: 318 passed, 3 skipped.
- Frontend lint, TypeScript, auth tests and isolated production build passed.
- Backend Ruff checks passed. Migration downgrade and upgrade passed on the disposable database.
- Synthetic basmati workflow covers upload, cited retrieval, follow-up, saved preference, persistence across a process restart, disabled memory, deletion and cross-user/organization denial.
- Playwright passed at 390px and 1440px for upload, document inspection and deletion, memory toggling and horizontal overflow checks.

## Files changed for this work

- Backend providers and configuration: `.env.example`, `backend/app/core/config.py`, `backend/app/trade_ai/ai_adapter.py`, `backend/app/trade_ai/ask/ollama_client.py`.
- Retrieval and orchestration: `backend/app/services/ask_documents.py`, `ask_embeddings.py`, `ask_store.py`, `ask_memory.py`, `backend/app/trade_ai/ask/schemas.py`, `orchestrator.py`.
- APIs and persistence: `backend/app/api/ask.py`, `backend/app/api/v1/agent_memory.py`, `market_workspace.py`, `outreach.py`, `backend/app/models/ask.py`, `__init__.py`, and migration `b8c9d0e1f2a3_memory_preferences.py`.
- Workspace UI: `frontend/src/components/ask/AskKnowledgeControls.tsx`, `AskDrawers.tsx`, `frontend/src/app/ask/page.tsx`, `frontend/src/lib/ask-api.ts`, `ask-types.ts`, `frontend/next.config.ts`.
- Tests and tooling: `backend/tests/test_ask_knowledge_workflow.py`, `test_ask_documents.py`, `test_ask_embeddings.py`, `test_agent_memory.py`, `test_ask_deep_research_profile.py`, `test_trade_ai.py`, `scripts/run_isolated_qa.py`, `scripts/check_ask_frontend_build.py`, `scripts/run_ask_knowledge_browser.py`, `tests/e2e/ask-knowledge-local.cjs`.
- Documentation: `docs/AI_ADAPTERS.md` and this report.
