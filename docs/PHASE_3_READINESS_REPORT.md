# Phase 3 independent AI Core

## Verdict

**NO-GO for production promotion.** The existing default and deterministic fallback remain unchanged. The opt-in native runtime works locally, and the experimental adapter was trained and evaluated. The evaluation does not establish sufficient numerical grounding, native tool accuracy or independently reviewed coverage. No production deployment, paid inference or public model publication took place.

## Architecture and boundaries

The `agroverse_native` provider runs an owned, loopback-only llama.cpp server with a random per-process bearer token. It loads the SHA-256-pinned `agroverse-agri-v3` GGUF, uses two CPU threads, a 2,048-token context and one inference slot. The backend enforces the existing organization settings, request budgets and selection policy. The provider is opt-in and is never the default. Health checks inspect the model catalog. Generation supports streaming and optional JSON Schema validation. The current model has no declared native tool-calling or vision capability. ASK retains its existing permission-checked orchestration.

Narrow, unambiguous calculations use Decimal-based tools before model inference. Unsupported units and excess allocations are rejected. A small rice-code snapshot links to the UN HS 2017 classification with its checked date. Other local HS entries remain suggestions. Verify product form and the current national tariff before filing. Structured grounding checks source quotes, scope, values and conflicts. The native provider also rejects certain unsupported literal contacts, URLs and measured values. This literal guard cannot establish arbitrary prose entailment or verify that a source is true. The standalone native tool contract validator has unit coverage and does not grant execution permission.

Existing private document access, MCP policies and manual outreach approval remain in force. Native embeddings are optional and require the original vector space, a trusted GGUF digest and reference vectors. No compatible real embedding artifact was available for validation. Disabling embeddings leaves lexical retrieval available where supported. No embedding model is silently substituted.

## Local setup

Run from the repository root on Windows with a configured local development database. The runtime installer downloads the pinned public llama.cpp CPU release if it is absent, verifies its archive and server hashes, and does not download model weights.

```powershell
Set-Location 'D:\AGO AI\Aggro-AI'
.\scripts\setup_native_runtime.ps1
$env:AGROVERSE_NATIVE_ENABLED = '1'
# Optional independent-mode test. The existing default remains unchanged.
$env:AGROVERSE_DISABLE_OLLAMA = '1'
# Start the existing local development services in this same environment.
.\scripts\start_local.ps1
```

The trusted GGUF must be present at `artifacts/agri-qwen-grounded-v3-f16.gguf`. An alternate path may be supplied through `AGROVERSE_NATIVE_MODEL_PATH` with the same pinned digest. `AGROVERSE_NATIVE_SERVER_PATH` may point to an administrator-managed compatible server. In Settings → AI Providers, enable AGROVERSE AI Core, test the connection, then select `agroverse-agri-v3` explicitly in ASK. Organization routing policy must allow the provider. This is an experimental local trial. The newly trained Phase 3 adapter is not registered or served.

To roll back, disable the provider in organization settings, select the previous model, unset `AGROVERSE_NATIVE_ENABLED` and `AGROVERSE_DISABLE_OLLAMA`, and restart the affected backend and worker. Existing Ollama and deterministic routes remain available according to policy. No model deletion is required. The preview reuses running services, so environment changes take effect only when those processes are restarted.

## Reproducible checks

```powershell
.\scripts\test_phase3_isolated.ps1 -Native
.\scripts\test_phase3_isolated.ps1 -Full
& .\backend\.venv\Scripts\python.exe -m tools.agri_finetune.phase3_data --check
& .\backend\.venv\Scripts\python.exe -m tools.agri_finetune.phase3_evaluate --validation-only
```

The isolated script creates a fresh loopback PostgreSQL cluster on a random port with a non-superuser runtime role, applies migrations and stops its own server. Set `-PostgresBin` if PostgreSQL binaries are elsewhere. Synthetic clusters are retained under ignored `tmp/phase3-pg-*` for inspection. The test-only network guard blocks non-loopback connections and application database/Ollama ports. `-Full` runs the non-integration suite. Tests marked integration need separate authorization and setup. `-Native` runs the targeted suite with actual local GGUF inference and an authenticated two-organization test.

## Dataset and training

The synthetic `tools/agri_finetune/data/phase3_v1/` release contains 240 training, 48 validation and 48 held-out examples across eight skills and English, Hindi and Roman-script Hinglish. The generator checks canonical JSONL, privacy patterns, split families, scenario separation and checksums. Review is automated and authored, without independent agricultural expert sign-off. These templated examples do not represent real market observations.

The training environment used Python with PyTorch 2.6.0+cpu, Transformers 4.57.6, Accelerate 1.16.0, PEFT 0.17.1 and safetensors 0.8.0. The backend used Python 3.14.2, FastAPI 0.166.0, HTTPX 0.29.0 and jsonschema 4.26.0. Runtime release and provenance are recorded in [the inventory](PHASE_3_INVENTORY.md). See the [llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) for the upstream API.

The bounded CPU experiment warm-started the grounded V3 LoRA adapter on local Qwen2.5-0.5B-Instruct. Twelve optimizer steps, batch size 1, accumulation 2, sequence length 2,048 and two CPU threads took 410.95 seconds. Validation answer-token loss fell from 0.944253 to 0.633533 over 48 examples and 997 answer tokens. This is a training metric, not proof of correctness. The adapter and checkpoints are in ignored `artifacts/agri-qwen-phase3-experiment/` and `artifacts/agri-qwen-phase3-experiment.checkpoints/`. Only trusted local checkpoints should be loaded.

```powershell
$py = '.\tmp\agri-training-smoke-venv\Scripts\python.exe'
& $py -m tools.agri_finetune.train --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean --warm-start-adapter artifacts/agri-qwen-grounded-v3 --encoding qwen-tools --train-file tools/agri_finetune/data/phase3_v1/train.jsonl --eval-file tools/agri_finetune/data/phase3_v1/validation.jsonl --output-dir artifacts/agri-qwen-phase3-experiment-new --steps 12 --accumulation 2 --batch-size 1 --max-length 2048 --cpu --cpu-threads 2 --checkpoint-every 6
```

Use a fresh output path. Offline training requires the local pretrained weights and training dependencies described in [fine-tuning setup](AGRICULTURAL_FINE_TUNING.md). Resume instructions and trusted checkpoint requirements are in that guide. The candidate has not been merged, exported to GGUF or promoted.

Checkpoint recovery was exercised from step 6 to step 7 using the saved optimizer state. The resumed validation answer-token loss was 0.721628 over 997 tokens, and the resume command exited successfully. Its artifact is in `artifacts/agri-qwen-phase3-resume-check/`.

## Paired evaluation

An identical stratified 24-example subset of the held-out set covered eight skills across three languages. The original base and candidate ran on CPU float32, two threads, up to 48 new tokens. Baseline/candidate scores were word F1 0.102/0.597 (24), required fact phrase recall 0.056/0.714 (21), evidence-supported fact recall 0.056/0.952 (21), citation-label validity 0/21 versus 21/21, numeric evidence support 0.619/0.357 (14), native tool pass 1/3 versus 2/3, and mean generation latency 8.23/5.15 seconds. Reference-number recall was 0.133/0.300 (15). Peak process RSS was 3.29 GB for the combined evaluation process. Reports are stored locally in `artifacts/phase3-base-vs-candidate.json`.

Scores are heuristic, citation-label validity is not entailment, and numeric support can penalize correct derived values. The small tool subset is far below the proposed 95% target. Test examples must remain held out. Larger independently reviewed evaluations and actual tool execution tests are required before promotion. The native runtime serves V3, not the experimental adapter. Native tool calling, authoritative current HS classification and complete live evidence verification remain unproven.

The separate paired V3/candidate comparison on those same 24 cases recorded word F1 0.373/0.597, evidence-supported fact recall 0.873/0.952 (21), citation-label validity 20/21 versus 21/21, native tool pass 2/3 for both and numeric support 0.361 (18) versus 0.357 (14). Different numeric denominators limit comparison. The results are in `artifacts/phase3-v3-vs-candidate.json`.

To reproduce the paired comparison with a fresh output path, run the following from the repository root. Omit `--baseline-adapter` for the original base comparison.

```powershell
$py = '.\tmp\agri-training-smoke-venv\Scripts\python.exe'
& $py -m tools.agri_finetune.phase3_subset --output artifacts/phase3-eval-new.jsonl
& $py -m tools.agri_finetune.evaluate --format v2 --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean --baseline-adapter artifacts/agri-qwen-grounded-v3 --adapter artifacts/agri-qwen-phase3-experiment --train-file tools/agri_finetune/data/phase3_v1/train.jsonl --eval-file artifacts/phase3-eval-new.jsonl --device cpu --base-dtype float32 --cpu-threads 2 --max-input-tokens 2048 --max-new-tokens 48 --limit 24 --output artifacts/phase3-comparison-new.json
```

### Promotion gates

| Gate | Target | Evidence and decision |
| --- | --- | --- |
| Deterministic arithmetic | 100% of reviewed cases | Synthetic contract checks pass. Independent review remains pending. |
| Native tool calls | At least 95% | Candidate 2/3, failed. |
| Tool argument validation | 100% | Local contract probes pass. End-to-end coverage remains incomplete. |
| Required fact recall | At least 90% | Phrase recall 0.714 on 21, failed. Evidence-supported recall 0.952 measures a different heuristic. |
| HS classification | At least 95% on reviewed cases | Independent official taxonomy evaluation pending. |
| Citation validity and factual support | 100% | Label validity 21/21, numeric support 0.357 on 14. Full claim validity unproven. |
| No fabricated contacts | Zero in reviewed tests | Literal rejection and synthetic checks pass. Open-ended claims remain unverified. |
| Tenant isolation | All mandatory checks | Targeted PostgreSQL cross-organization test passes. Full security review remains pending. |
| Independent inference | No required Ollama calls | Authenticated local native test passed with port 11434 blocked. |
| General regression | No unacceptable regression | Broad independent evaluation remains pending. |

## Verification and limitations

| Check | Result |
| --- | --- |
| Isolated backend suite | 696 passed, 4 skipped, 4 integration tests deselected, 11 warnings, 222.66 s |
| Native runtime suite | 113 passed, 1 warning, 90.94 s, including actual GGUF inference and synthetic document retrieval |
| Training utility tests | 18 passed |
| Backend Ruff | Passed |
| Frontend lint, TypeScript, auth tests and production build | Passed, 2 auth tests and 66 static pages |
| Checkpoint resume | Passed from step 6 to 7 |

The isolated suite uses a disk-only synthetic inbox and blocks external network access. Skips and deselections include environment-dependent checks. The frontend build used loopback-only API configuration.

### CPU benchmark

On the Windows i3-7100T, three synthetic prompts used two threads and a 32-token limit. Native startup was 5.89 s, mean 0.98 s, P95 1.25 s, sampled combined working set 1.20 GB and throughput 1.02 requests/s. Both requests in the two-client probe completed. Direct Transformers startup was 17.91 s, mean 22.61 s, P95 59.11 s, sampled working set 2.30 GB and throughput 0.044 requests/s. The first Transformers request took 59.11 s, making the mean especially sensitive to cold-start conditions. No warmup, repeated trials or controlled disk cache were used. Native first-token times were 0.25–0.42 s. Transformers first-token time and concurrency were not measured. The native server produced an incorrect percentage explanation in one prompt, reinforcing the need for deterministic calculation routing. Reports are in ignored `artifacts/phase3-bench-*.json`.

The isolated authenticated ASK test uses a fresh database and synthetic organizations, tests native inference, retrieves a synthetic document with its citation and denies cross-organization access. The critical 30 minus 20 tonnes regression is covered by deterministic tests and the ASK API integration test. Native runtime tests block calls to port 11434. Public web search and fetch were tested separately using permitted public pages, without paid APIs. Five search results were returned and two of three attempted page fetches succeeded. These are potential source pages, not verified buyers or published contacts. Live supplier, registry, MCP and full browser acceptance workflows remain unverified.

The runtime uses one slot per backend process, so multiple workers can each load a model. It needs deployment-level resource controls, independent security review, broader cancellation and failure tests, real compatible embedding verification and representative benchmarks before production. A model catalog check establishes availability and does not prove model accuracy. No external outreach was sent.
