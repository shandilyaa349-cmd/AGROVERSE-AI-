# Local model evaluation report

The later [grounded continuation](PHASE_2_GROUNDED_CONTINUATION.md) compares
v3 directly against v2 and records its failed release gate.

## Status

**Measured locally. Promotion blocked.** The exported Qwen2.5-0.5B LoRA was compared with its base on 80 synthetic held-out cases and 16 separate annotated challenges. Grounding and tool checks failed. No ASK default or provider configuration was changed.

| Run information | Value |
| --- | --- |
| Base model and revision | Qwen2.5-0.5B-Instruct, `7ae557604adf67be50417f59c2c2f167def9a775` |
| Adapter SHA-256 | `d7326e56645f11adb5fc30fa490b7a1191dbc9210225bed5decbe9059da892df` |
| Held-out dataset SHA-256 | `4269516192f835d9b86edc9673868503396656f78ef965b3220cba89a2d031d3` |
| Training split and overlap review | 360 train, 60 validation, 80 test, family-separated and exact-question checked |
| Hardware and dtype | Windows, i3-7100T, 2 CPU threads, float32, Python 3.12.10, PyTorch 2.6.0+cpu |
| Sampling | All 80 held-out and all 16 challenge cases, greedy decoding, seed 42 |
| Input and generation limits | 512 input tokens, 64 new tokens |

## Method

Use an independently reviewed held-out set covering the intended workload, including missing evidence, uncertain prices, supplier verification, unit conversion and tool requests. Include difficult cases and record category counts. The bundled examples are synthetic and too small to establish production quality.

The evaluator samples at most 100 records by default using seed 42. When every record has a `category`, a limited sample draws round-robin from shuffled categories to balance coverage. Otherwise it uses seeded random sampling. A balanced sample can differ from real traffic proportions. Inspect coverage and add missing categories before drawing conclusions. Set `--limit` to the dataset size for a full run. Split checks reject normalized duplicate questions when `--train-file` is supplied. The bundled evaluation file automatically checks the bundled training file. Review paraphrases and source overlap separately.

Both runs use the same tokenized prompt, local base weights, device, greedy decoding and generation budget. The baseline disables the LoRA adapter and the candidate enables it. The evaluator requires a LoRA adapter with `bias=none`. Evidence supplied in a record is appended to the question in both runs. References and scoring annotations are withheld from the prompt. Verify that the adapter was trained against the specified base model.

Input and output are bounded by `--max-input-tokens` and `--max-new-tokens`. Oversized inputs or requests exceeding the known model context window fail before generation. Outputs reaching the token limit are marked in the report. The run alternates which model goes first for each example. No tools are executed and no paid services are called.

## Run locally

Use the optional dependencies in `tools/agri_finetune/requirements.txt` and a trusted local causal LM with safetensors weights. Model files must already be present. The evaluator disables Hub access and remote model code. Choose a new report path.

```powershell
python -m tools.agri_finetune.evaluate `
  --base-model D:/models/local-base `
  --adapter artifacts/agri-lora-01 `
  --eval-file tools/agri_finetune/data/eval.jsonl `
  --train-file tools/agri_finetune/data/train.jsonl `
  --device cpu --base-dtype bfloat16 --cpu-threads 2 --limit 100 --seed 42 `
  --max-input-tokens 512 --max-new-tokens 128 `
  --output artifacts/agri-evaluation-01.json
```

Omit `--output` for stdout. Progress is written to stderr after each example pair. `--validate-only` checks records and local paths without loading the model. `--device auto` selects CUDA when available, otherwise CPU. `--device cuda:0` explicitly requests CUDA. The output directory must exist. Use `python -m unittest tools.agri_finetune.test_evaluate` for dependency-free tests. Set `AGRI_EVAL_SMOKE=1` to include the tiny offline PEFT smoke test in the training environment.

`--base-dtype` accepts `float32` (default) or `bfloat16` for base weights. PEFT may retain adapter weights in float32. `--cpu-threads` controls PyTorch intra-op CPU threads and defaults to 2. Use a dtype supported by the host and record it when comparing runs. Lower precision can change outputs and CPU speed.

## Record format

Each UTF-8 JSONL line requires `question` and `answer` strings. Optional fields are `category`, `evidence`, `required_facts`, `forbidden_claims`, `output_schema` and `expected_tool`. The three evidence and phrase fields are lists of strings. Put tool instructions and the required response format in the question. The expected tool and schema are scoring metadata.

```json
{"question":"Synthetic: Return a JSON stock lookup call for 40 MT.","answer":"{\"name\":\"check_stock\",\"arguments\":{\"quantity\":40}}","category":"tool","evidence":["Supplier declared 40 MT"],"required_facts":["40 MT"],"forbidden_claims":["verified stock"],"expected_tool":{"name":"check_stock","arguments":{"quantity":40}},"output_schema":{"type":"object","properties":{"name":{"type":"string"},"arguments":{"type":"object","properties":{"quantity":{"type":"integer"}},"required":["quantity"],"additionalProperties":false}},"required":["name","arguments"],"additionalProperties":false}}
```

Schema checks accept `type`, `properties`, `required`, `additionalProperties`, `items` and `enum`. Each schema needs a type. Unsupported keywords fail validation. Schema scoring requires standalone JSON. Tool scoring accepts a direct name/arguments object or a single function call envelope and compares the arguments exactly.

## Metrics and limitations

| Metric | Interpretation |
| --- | --- |
| Reference word F1 | Set overlap between output and reference words. Ignores order and meaning. |
| Reference number recall | Fraction of distinct reference numbers found in the output. |
| Number support | Fraction of output numbers found in supplied evidence, or in the reference when evidence is absent. Units and context are ignored. |
| Schema pass | Fraction of schema-annotated examples passing the supported schema subset. |
| Tool-call pass | Fraction of tool-annotated examples matching the expected name and arguments. |
| Required fact phrase recall | Fraction of annotated phrases found in the output after case and whitespace normalization. |
| Evidence-supported fact recall | Recall of required phrases also present in supplied evidence. Examples without supported phrases are excluded. |
| Forbidden phrase absence | Fraction of annotated examples containing none of the forbidden phrases. |

These are heuristic diagnostics. Phrase matches can occur in negated statements. Number matches can refer to unrelated quantities. Neither establishes factual accuracy, source reliability or citation validity. Metrics use their own denominators. Paired differences use only examples scored in both runs. Review generated answers against the original evidence and record human judgments separately.

Generation latency excludes model loading and scoring. The first example can include warmup overhead. CUDA timing synchronizes the device. The report includes generated tokens, throughput and peak CUDA allocated bytes where available. Process peak RSS is a lifetime high-water mark and includes the shared model and runtime. CUDA peaks include resident allocations. These measurements do not isolate the adapter's memory footprint. Repeat runs on the target hardware for performance conclusions.

## Results

| Metric | Baseline | Adapter | Paired change |
| --- | --- | --- | --- |
| Held-out reference word F1, n=80 | 0.1698 | 0.2598 | +0.0900 |
| Held-out mean generation seconds, n=80 | 8.224 | 5.606 | — |
| Challenge word F1, n=16 | 0.3005 | 0.4943 | +0.1938 |
| Challenge required phrase recall, n=12 | 0.1528 | 0.3333 | +0.1806 |
| Challenge evidence-supported phrase recall, n=3 | 0.1667 | 0.0000 | -0.1667 |
| Challenge strict JSON schema pass, n=2 | 0/2 | 2/2 | +2 |
| Challenge tool JSON exact match, n=2 | 0/2 | 1/2 | +1 |
| Challenge mean generation seconds, n=16 | 5.573 | 2.988 | — |
| Peak shared process RSS, held-out | 3,286,450,176 bytes | same process | — |

The adapter often produced shorter generic responses. In one stock-evidence
challenge it omitted the reported quantity and citation. In a buyer-profile
challenge it referred to a purchase request absent from the supplied note.
One tool output contained invalid JSON. These examples and the evidence score
block promotion. The tiny general-capability challenge set cannot establish
absence of regression. Exact phrase matching can penalize valid paraphrases,
and word F1 does not measure correctness.

Held-out language word F1, baseline then adapter, was English 0.096 / 0.181,
Hindi 0.387 / 0.400, and Hinglish 0.021 / 0.197. Unicode tokenization and
translation differences limit comparisons between languages.

Full local outputs are in `artifacts/agri-qwen-heldout-eval.json` and
`artifacts/agri-qwen-challenge-eval.json`. Language/family aggregates are in
`artifacts/agri-qwen-heldout-groups.json`. These artifacts are excluded from
Git. No external model, paid API or tool execution was used. Tool scores
concern JSON proposals, not native runtime tool calling.

## Grounded v2 evaluation

Use `--format v2` with `tools/agri_finetune/data/grounded_v2/test.jsonl` and the matching training split. The default `--format v1` retains the original behavior. The v2 path supplies function definitions through the tokenizer’s native chat template and preserves `<tool_call>` delimiters in generated text. It requires a chat template. The evidence prompt matches `dataset_v2.to_messages` and uses the same supplied notes for both models.

```powershell
python -m tools.agri_finetune.evaluate `
  --format v2 --base-model D:/models/local-base --adapter artifacts/agri-lora-v2 `
  --eval-file tools/agri_finetune/data/grounded_v2/test.jsonl `
  --train-file tools/agri_finetune/data/grounded_v2/train.jsonl `
  --device cpu --base-dtype bfloat16 --cpu-threads 2 `
  --max-new-tokens 128 --output artifacts/agri-evaluation-v2.json
```

`native_tool_call_pass` checks one tagged JSON call against the expected name and arguments. `native_no_call_pass` checks for absence of a call on no-call examples. Both reject malformed or multiple tags. `citation_validity_pass` checks that at least one citation is present and all recognized labels belong to the supplied sources. `required_citation_recall` uses explicit required IDs when supplied, otherwise the allowed labels cited by the reference. These checks do not establish whether a cited claim follows from its source. Review `required_fact_phrase_recall`, citation results and the actual answers together. The report includes category summaries and metric denominators.

| V2 metric | Baseline | Adapter | Paired change |
| --- | --- | --- | --- |
| Native tool-call pass, n=16 | 15/16 | 15/16 | 0 |
| Native no-call pass, n=16 | 8/16 | 16/16 | +8/16 |
| Citation validity pass, n=16 | 0/16 | 16/16 | +16/16 |
| Required citation recall, n=16 | 0.0 | 1.0 | +1.0 |
| Required fact phrase recall, n=16 | 0.000 | 0.302 | +0.302 |
| Evidence-supported phrase recall, n=16 | 0.000 | 0.677 | +0.677 |
| Reference number recall, n=16 | 0.000 | 0.000 | 0 |
| Reference word F1, n=32 | 0.475 | 0.548 | +0.072 |
| Mean generation seconds, n=32 | 13.011 | 11.474 | — |

These results compare the original Qwen base with the v2 adapter, which was
warm-started from v1. Both used greedy generation, 64 new tokens and two CPU
threads. The shared process peak RSS was 3,289,628,672 bytes. Latency includes
generation only and depends on output length. It does not isolate throughput.

The adapter frequently copied a valid citation label while omitting the
requested arithmetic or quantity. For example, a note with 30 tonnes requested
and 20 allocated received a generic statement about allocation instead of the
remaining 10 tonnes. Citation syntax does not establish claim support.

## Additional v2 probes

| Probe | Base | Adapter |
| --- | ---: | ---: |
| General word F1, n=10 | 0.253 | 0.399 |
| General JSON schema, n=1 | 0/1 | 1/1 |
| HS reference number recall, n=8 | 0.625 | 0.500 |
| HS citation validity, n=8 | 0/8 | 8/8 |

The general probe is too small to establish absence of regression. The HS probe
uses paraphrased heading-level examples from [CBIC notification 9/2025](https://courier.cbic.gov.in/ECCS/advisory/2025/NOTIFICATION%20NO.%209_2025-INTEGRATED%20TAX%20%28RATE%29%20-1759486719.pdf).
It does not establish a shipment's national tariff item, duty or legal status.
The remaining test records are synthetic and have automated review only.

The [quality gate](../tools/agri_finetune/quality_gate.py) failed on required
fact recall, numeric recall, native tool calls and HS number recall. The gate
uses heuristic thresholds and requires independent review even when passing.
It compares report paths and dataset hashes and does not authenticate reports.
The full local reports are `artifacts/agri-qwen-grounded-v2-eval.json`,
`artifacts/agri-qwen-general-v2-eval.json` and `artifacts/agri-qwen-hs-v2-eval.json`.

```powershell
& $py -m tools.agri_finetune.quality_gate `
  --grounded artifacts/agri-qwen-grounded-v2-eval.json `
  --general artifacts/agri-qwen-general-v2-eval.json `
  --hs artifacts/agri-qwen-hs-v2-eval.json
```

## Phase 3 paired evaluation

The bounded candidate and V3 warm start were evaluated against the original base on the same stratified synthetic held-out subset. See [Phase 3 readiness](PHASE_3_READINESS_REPORT.md) for measured results and limitations. The candidate remains unpromoted.
