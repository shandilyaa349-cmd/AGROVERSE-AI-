# Phase 3 file inventory

The working tree already contained unrelated changes. The files below contain Phase 3 work or narrowly scoped corrections made during verification. Existing changes in shared files were preserved.

## Backend

- `backend/app/trade_ai/ask/native_runtime.py` — managed native inference
- `backend/app/trade_ai/ask/native_math.py` — deterministic arithmetic and quantity handling
- `backend/app/trade_ai/ask/native_grounding.py` — structured evidence and literal checks
- `backend/app/trade_ai/ask/native_router.py` — tool routing and contract validation
- `backend/app/trade_ai/ask/native_embeddings.py` — opt-in compatible local embeddings
- `backend/app/trade_ai/ask/orchestrator.py` — deterministic calculation and HS routes, draft and reference handling, cancellation checks
- `backend/app/services/ai_providers.py` and `backend/app/services/ai_routing.py` — native provider and explicit selection
- `backend/app/api/v1/ai_providers.py` — provider management API
- `backend/app/api/ask.py`, `backend/app/services/ask_embeddings.py` and `backend/app/services/document_intelligence.py` — native embedding integration
- `backend/app/services/ask_dispatch.py` — lease compatibility correction

## Tests

- `backend/tests/test_native_core.py`
- `backend/tests/test_native_core_live.py`
- `backend/tests/test_native_math.py`
- `backend/tests/test_native_grounding.py`
- `backend/tests/test_native_router.py`
- `backend/tests/test_native_embeddings.py`
- `backend/tests/test_ai_routing.py` — select health records by provider ID
- `backend/tests/test_ask_security.py` — scan active bundle output without traversing old build caches
- `backend/tests/test_security_controls.py` — separate source and active-bundle scanning from local artifacts and build caches
- `backend/tests/test_ollama_model_integration.py` — import ordering only

Ruff also sorted imports in `backend/alembic/versions/a1b2c3d4e5f7_shortlist_status_and_inquiry_read_tracking.py`, `a4b5c6d7e8f9_ask_answer_feedback.py`, `b2c3d4e5f6a8_outreach_draft_metadata_and_verification_checked_at.py`, `c9d0e1f2a3b4_agent_approval_requests.py` and `d7f0a19b4c62_regional_preferences.py`.

## Training and scripts

- `tools/agri_finetune/phase3_data.py`, `phase3_evaluate.py`, `phase3_subset.py`, `phase3_public_probe.py` and `benchmark_native.py`
- `tools/agri_finetune/native_tools.py` and `test_native_tools.py`
- `tools/agri_finetune/test_phase3_data.py` and `test_phase3_evaluate.py`
- `tools/agri_finetune/data/phase3_v1/` — manifest, line-ending rules and three synthetic splits
- `scripts/setup_native_runtime.ps1`, `test_phase3_isolated.ps1`, `phase3_network_guard.py` and `start_preview.ps1`

## Interface and documentation

- `frontend/src/app/settings/ai-providers/page.tsx`
- `docs/PHASE_3_INVENTORY.md`, `PHASE_3_READINESS_REPORT.md` and this inventory
- `docs/AGRICULTURAL_FINE_TUNING.md`, `ASK_MODEL_INTEGRATION.md`, `MODEL_EVALUATION_REPORT.md` and `PRODUCTION_READINESS_REPORT.md`

Model weights, checkpoints, raw evaluation reports, downloaded runtime and disposable databases are ignored local artifacts. No Git publication was performed.
