# Phase 3 inventory

## Decision and scope

Phase 2 candidates remain unpromoted. The v3 report records 37/48 exact arithmetic results (77.1%, below the 90% gate), 15/16 native tool proposals and 3/8 HS citation validity. All 12 missing/conflicting cases passed, while price passed 0/6 and percentage 1/6. The isolated runtime probe covered seven of eight selected math cases and two tool proposals. One ASK client example succeeded without executing a tool. These observations do not establish end-to-end readiness. See [Phase 2 continuation](PHASE_2_GROUNDED_CONTINUATION.md) and [evaluation](MODEL_EVALUATION_REPORT.md).

This inventory covers the local working tree, including untracked reports and ignored artifacts. Existing changes were preserved. No downloads, service stops, model registration, paid requests, deployment or Git publication were performed.

## Evidence and artifacts

| Evidence | Location | Interpretation |
| --- | --- | --- |
| Dataset v1 | `tools/agri_finetune/data/prototype_v1/` | 360 train, 60 validation, 80 test. Manifest lists split and source hashes. Synthetic, automated review only. |
| Dataset v2 | `tools/agri_finetune/data/grounded_v2/` | 160 train, 32 validation, 32 test. Family-separated synthetic grounding and tool examples. [Dataset report](AGRICULTURAL_DATASET_V2_REPORT.md). |
| Arithmetic v3 | `tools/agri_finetune/data/grounded_math_v3/` | 256/32/48 arithmetic examples with additional v2 tool replay in train/validation. English test, repeated templates. |
| Training | `artifacts/agri-qwen-grounded-v3/`, `artifacts/agri-qwen-grounded-v3.checkpoints/step-000280/` | Local adapter and checkpoint. Reported 280 steps, validation loss 1.03054 to 0.04658. Checkpoint optimizer state must be trusted. |
| Evaluation | `artifacts/agri-qwen-v3-{math,replay,general,hs}-comparison.json` | Local comparison reports against v2. Prior general and HS sets were inspected during development. |
| Runtime | `artifacts/agri-qwen-grounded-v3-{ollama,ask-client}.json` and `artifacts/agri-qwen-grounded-v3-f16.gguf` | Isolated test evidence. Manifest digest identifies an Ollama manifest and differs from the GGUF file hash. |

SHA-256 checks against the reports

| File | Expected SHA-256 |
| --- | --- |
| Base `artifacts/models/Qwen2.5-0.5B-Instruct-clean/model.safetensors` | `fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe` |
| `artifacts/agri-qwen-grounded-v2/adapter_model.safetensors` | `442854fa6f8b3a626437c028017c05c3c60845e5efe283d602d23e037500ec51` |
| `artifacts/agri-qwen-grounded-v3/adapter_model.safetensors` | `f23ca953de1b20a50a4dc2d8b97f774d4cdb59c3ae056f712cc39e5cdf42358f` |
| `artifacts/agri-qwen-grounded-v3-f16.gguf` | `bc209d37d3caeae7bfa3d12adabd84661b19535f73f751b9102abcb77d34fe25` |

The base weight, v2 and v3 adapter files, and v3 GGUF matched the expected SHA-256 values above. The v1 dataset manifest hashes also matched all four listed files. No manifest digest was verified against a running Ollama server.

## ASK integration points and controls

- `backend/app/api/ask.py` authenticates requests, sets tenant RLS context and validates model selection. Conversation access checks organization and user ownership. `backend/app/services/ask_store.py` assembles requests, checks workspace policy and carries explicit cloud, web and directory consent into execution.
- `backend/app/trade_ai/ask/orchestrator.py` coordinates planning, budgets, source handling and evidence-qualified contacts. `backend/app/trade_ai/ask/ollama_client.py` resolves installed tags and offers deterministic fallback. Local default documented as `llama3.2:3b`; process overrides and explicit selection can affect routing. See [ASK integration](ASK_MODEL_INTEGRATION.md).
- `backend/app/trade_ai/ask/ollama_model.py` checks GGUF headers and file hashes and inspects loopback metadata with proxies and redirects disabled. It rejects remote-backed metadata. Metadata checks do not pin subsequent inference to the inspected digest. New tags and default changes require separate authorization.
- `backend/app/security/ask_guards.py` supplies public URL and redirect validation, byte caps, untrusted-content wrapping, tool policy, tenant concurrency and export sanitization. `backend/app/services/workspace_policy.py` enforces endpoint permissions. Public fetch handling in `backend/app/trade_ai/ask/providers.py` uses redirect validation and bounded reads. Source text remains untrusted and tool authorization must remain independent of model output.
- `tools/agri_finetune/phase2_gate.py` checks report identities, dataset hashes, row coverage, exact results, abstention, tool calls and regression metrics. Its thresholds are heuristic. The gate requires independent review even on pass.

## Environment and gaps

Local inspection found an i3-7100T with 2 cores and 4 logical processors, 7.82 GiB visible RAM and about 1.88 GiB free at inspection. Existing backend and training Python environments, converter dependencies and converter checkout were present. Ports 11434, 8001, 3001 and 5439 had no listeners at inspection. This is a point-in-time observation. No live provider or database contract was tested. The documented local API and database ports are 8001 and 5439.

The base revision is documented as `7ae557604adf67be50417f59c2c2f167def9a775`. Checkpoint and merged-model provenance, full runtime quality and current installed tags require separate verification. Reports describe isolated earlier tests. Independent expert review, fresh representative test cases, multilingual evaluation and full browser workflow remain open. Numeric literal support can misclassify calculated results. The exact-result score covers a narrow output format.

Security review gaps include browser bearer-token storage, operational retention and staging verification of role grants, TLS, CORS and provider contracts. See [security hardening review](SECURITY_HARDENING_REVIEW.md). No secret values or environment file contents were inspected or recorded. The working tree contains concurrent changes, so source observations apply to the inspected working copy.
