# Phase 2 grounded continuation

The earlier v2 adapter could cite `[S1]` while returning an incorrect quantity.
This continuation tests whether explicit synthetic calculations and missing-data
examples improve exact answers. It does not change ASK routing or authorize
model promotion.

## Dataset and evaluation

`tools/agri_finetune/data/grounded_math_v3/` contains 256 synthetic training
examples, 32 validation examples and 48 test examples. The training and
validation splits also contain 24 and 4 tool-call examples respectively replayed
from their corresponding v2 splits. The v2 test split is excluded from training.

The eight synthetic families cover unallocated quantities, lot totals, mass
conversion, goods value, percentage, shortfall, missing prices and conflicting
records. Training questions include English, Hindi and Hinglish. Validation and
test questions use English. Source notes remain in English. Generated split
checks reject duplicate questions and cross-split identical evidence. Repeated
templates limit generalization, and no independent expert review has occurred.

The exact-result score requires the requested `Result: <value> <unit>. [S1]`
format, matching value and unit, and no additional claims. Missing or conflicting
evidence requires `Result: unavailable. [S1]`. It measures a narrow structured
task and cannot establish unrestricted answer quality or source entailment.
The generic numeric-support metric matches numbers literally in the source.
It can mark a correctly calculated value unsupported, so use the exact-result
score for these arithmetic fixtures and review the derivation separately.
The prior v2 test is now a regression probe because its outputs informed this
continuation. A separate independently authored test set is required for release.

```powershell
$py = './tmp/agri-training-smoke-venv/Scripts/python.exe'
& $py -m tools.agri_finetune.grounded_math --check
& $py -m unittest tools.agri_finetune.test_grounded_math tools.agri_finetune.test_phase2_gate
& $py -u -m tools.agri_finetune.train `
  --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean `
  --train-file tools/agri_finetune/data/grounded_math_v3/train.jsonl `
  --eval-file tools/agri_finetune/data/grounded_math_v3/validation.jsonl `
  --output-dir artifacts/agri-qwen-grounded-v3-new `
  --warm-start-adapter artifacts/agri-qwen-grounded-v2 --encoding qwen-tools `
  --cpu --cpu-threads 2 --base-dtype float32 --gradient-checkpointing `
  --batch-size 1 --accumulation 1 --max-length 2048 --steps 280 `
  --learning-rate 0.0001 --checkpoint-every 20
```

Use a new output directory. Recovery uses the same arguments and a trusted
complete checkpoint through `--resume-from`. Evaluation must use the exact
exported candidate and the training split for overlap checks. The phase gate
checks exact results, abstention, citation validity, numeric recall and native
tool proposals. Its thresholds are heuristic and passing still requires independent
review and explicit authorization before any ASK selection or deployment.

## Measured training run

The local run completed 280 optimizer steps in 1,700.78 seconds, excluding
initial model loading. It warm-started from the v2 adapter using float32 CPU,
two threads, batch size 1, gradient checkpointing and learning rate 0.0001.
Validation answer-token loss changed from 1.03054 to 0.04658 over 540 tokens.
The adapter is `artifacts/agri-qwen-grounded-v3/` with SHA-256
`f23ca953de1b20a50a4dc2d8b97f774d4cdb59c3ae056f712cc39e5cdf42358f`.
The final checkpoint is `artifacts/agri-qwen-grounded-v3.checkpoints/step-000280/`.
Weights, checkpoints and evaluation outputs remain local and ignored by Git.

On the 48-example new arithmetic test, exact-result pass was 0/48 for v2 and
37/48 for v3. Both use the same base and greedy decoding settings. The v2
model often omitted the newly requested output format, so this comparison
measures the structured task as a whole. V3 passed all 12 missing/conflicting
cases, all 24 remainder/total/mass/shortfall cases, 1/6 percentage cases and
0/6 price cases. The 90% exact-result gate failed.

| Regression probe | V2 | V3 |
| --- | ---: | ---: |
| Prior grounded required fact recall, n=16 | 30.2% | 34.9% |
| Prior grounded numeric recall, n=16 | 0% | 31.3% |
| Prior grounded citation validity, n=16 | 16/16 | 16/16 |
| Native tool calls, n=16 | 15/16 | 15/16 |
| HS citation validity, n=8 | 8/8 | 3/8 |
| HS numeric recall, n=8 | 50% | 62.5% |
| General word F1, n=10 | 0.399 | 0.448 |
| General numeric recall, n=4 | 75% | 66.7% |

The new model regressed on HS citation validity. The gate failed on exact
results, native tools, grounded fact and numeric recall, and HS checks. Do not
promote this candidate. The general and HS sets were previously inspected and
are regression probes, not fresh independent tests.

Reports are `artifacts/agri-qwen-v3-{math,replay,general,hs}-comparison.json`.
The `baseline` entries refer to v2 in these files. The math family breakdown is
`artifacts/agri-v3-math-groups.json`.

## Export and isolated runtime

The merged safetensors model passed a single next-token comparison with maximum
absolute logit difference 0.00002193. Its F16 GGUF is
`artifacts/agri-qwen-grounded-v3-f16.gguf` with SHA-256
`bc209d37d3caeae7bfa3d12adabd84661b19535f73f751b9102abcb77d34fe25`.
Ollama imported it into the separate test store as `agri-qwen-eval:v3`, manifest
`f58bfbdf619c70869895396a93f3b23f1c8ba268eec29bc65e38ccd6316972c7`.
Seven of eight selected math probes and two of two tool proposals passed.
This small selection does not replace the full held-out result. The existing
ASK client answered a synthetic 30 minus 20 tonne question correctly and
returned one schema-validated tool proposal. No tool was executed. The isolated
server was stopped and the normal ASK configuration and Ollama store were untouched.

Local runtime reports are `artifacts/agri-qwen-grounded-v3-ollama.json` and
`artifacts/agri-qwen-grounded-v3-ask-client.json`.

```powershell
$base = 'artifacts/models/Qwen2.5-0.5B-Instruct-clean'
$train = 'tools/agri_finetune/data/grounded_math_v3/train.jsonl'
& $py -m tools.agri_finetune.evaluate --format v2 --base-model $base `
  --adapter artifacts/agri-qwen-grounded-v3-new --train-file $train `
  --eval-file tools/agri_finetune/data/grounded_math_v3/test.jsonl `
  --device cpu --base-dtype float32 --cpu-threads 2 --max-input-tokens 2048 `
  --max-new-tokens 64 --limit 100 --output artifacts/agri-v3-math-new.json
& $py -m tools.agri_finetune.evaluate --format v2 --base-model $base `
  --adapter artifacts/agri-qwen-grounded-v3-new --train-file $train `
  --eval-file tools/agri_finetune/data/grounded_v2/test.jsonl `
  --device cpu --base-dtype float32 --cpu-threads 2 --max-input-tokens 2048 `
  --max-new-tokens 64 --limit 100 --output artifacts/agri-v3-replay-new.json
& $py -m tools.agri_finetune.phase2_gate `
  --math artifacts/agri-v3-math-new.json --replay artifacts/agri-v3-replay-new.json `
  --hs artifacts/agri-v3-hs-new.json --general artifacts/agri-v3-general-new.json
```

The evaluator defaults to the unadapted base model. To compare against the
previous v2 adapter on the same test, add
`--baseline-adapter artifacts/agri-qwen-grounded-v2`. Both adapters then share
the same local base and generation settings. Use a different output path.
Generate the HS and general reports with the same comparison arguments and
their respective `hs_grounding_v1.jsonl` and `general_regression_v1.jsonl` files.
