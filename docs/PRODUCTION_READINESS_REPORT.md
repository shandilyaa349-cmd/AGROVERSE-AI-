# Agricultural model production readiness

## Decision

**NO-GO — do not promote an agricultural adapter to the ASK default.**
The v1 model was actually trained and imported into an isolated local Ollama
store. It failed grounding and native tool-call checks. A separate grounded
v2 continuation also failed the held-out quality gate. No production deployment,
paid inference or external outreach was performed.

The [v3 grounded continuation](PHASE_2_GROUNDED_CONTINUATION.md) improved
structured arithmetic to 37/48 exact results, below the 90% gate. HS citation
validity regressed to 3/8 and native tool calls remained 15/16. It is also NO-GO.

## Verified locally

- The [training report](TRAINING_REPORT.md) records the actual pretrained base,
  training parameters, validation losses, hashes, adapter and checkpoints.
- The [evaluation report](MODEL_EVALUATION_REPORT.md) records paired tests and
  limitations. Synthetic examples and token loss do not establish domain accuracy.
- The [Ollama report](OLLAMA_MODEL_INTEGRATION.md) records a successful isolated
  v1 and v2 import and inference transport, plus failed quality checks. The normal
  Ollama store, ASK default and deterministic fallback remain unchanged.
- The v2 adapter produced valid citation labels on 16/16 grounded examples,
  but reference number recall was 0/16 and native tool calls passed 15/16.
  The executable quality gate failed. An actual ASK-client synthetic answer
  incorrectly reported zero unallocated tonnes when 10 remained.
- All 47 training-package tests passed, including offline checkpoint recovery
  and evaluator smoke tests. The 21 Ollama preparation tests passed.
- An isolated PostgreSQL 16 cluster with a non-bypass application role passed
  the live ASK API/RLS/SSE, dataset, vault and integration isolation test.
  A focused suite passed 101 tests with two filesystem-wide secret scans
  deselected. No production database was accessed.
- Targeted secret scanning of the new training and integration source found no
  matches. This does not establish that all repository files or bundles are clean.

## Release gates

1. Obtain independent agricultural and native-language review of training data,
   held-out prompts, source rights and privacy screening. The current examples
   are synthetic and automatically checked. Do not ingest restricted material.
2. Require independently verified factual grounding, correct citations, reliable
   native tool calls, multilingual performance and no material general regression.
   Review actual answers, including unsupported claims and prompt injection.
3. Test the exact exported artifact in the target Ollama version with ASK,
   RAG, MCP, organization isolation and fallback. A metadata check cannot approve
   a model. Verify failure recovery, resource limits and the rollback path.
4. Obtain explicit release approval. Keep the existing model and provider policy
   in place until all gates pass.

## Rollback

Remove the explicit candidate selection or restore the previous `OLLAMA_MODEL`
configuration and restart only the affected application process if needed.
Confirm the previous tag and deterministic fallback work. Preserve the candidate
hashes and restricted evaluation evidence for investigation. No model deletion is
needed. See [ASK integration](ASK_MODEL_INTEGRATION.md).

## Phase 3 decision

NO-GO for promoting the experimental model. The opt-in independent runtime passed a local authenticated smoke test, while numerical grounding and native tool accuracy remain below acceptance. See [Phase 3 readiness](PHASE_3_READINESS_REPORT.md) for evidence and rollback.
