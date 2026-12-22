# Agricultural model fine-tuning

## Optional Mistral / TRL preparation

The local exporter prepares text-only SFT data for a future TRL experiment.
It performs no uploads, training, cloud API calls or model promotion. The
existing Qwen runtime and release gates remain unchanged. From the repository
root, choose a new output directory.

```powershell
& .\backend\.venv\Scripts\python.exe -m tools.agri_finetune.export_trl `
  --train tools/agri_finetune/data/grounded_math_v3/train.jsonl `
  --validation tools/agri_finetune/data/grounded_math_v3/validation.jsonl `
  --exclude-tool-examples `
  --output tmp/mistral-trl-text
```

The export includes question, evidence and answer in the `text` field and
records split hashes and excluded tool rows. Tool examples are rejected unless
explicitly excluded. Overlapping questions are rejected.
The source data is synthetic and has no independent expert approval. Keep the
held-out test set separate. Text-only SFT does not teach native tool calling.

The [Mistral 7B v0.3 model card](https://huggingface.co/mistralai/Mistral-7B-v0.3)
lists Apache-2.0. The model is a base model, so use a consistent text format
and evaluate against that format. Check the [TRL SFT configuration](https://huggingface.co/docs/trl/en/sft_trainer)
against the installed container version before using a job command. The
example's older container and CLI flags are version-dependent.

Vertex custom GPU training and GCS storage can incur charges. The supplied
L4 job is not authorized by the project's zero-paid-infrastructure constraints.
Do not submit it without explicit budget approval. If approved later, use a
private bucket, least-privilege service account and secret management. Avoid
putting tokens in job arguments or logs. See [Google's training requirements](https://cloud.google.com/vertex-ai/docs/training/code-requirements).
No endpoint deployment is needed to evaluate a downloaded adapter locally.

The optional local pipeline trains a PEFT LoRA adapter with Hugging Face
Accelerate. It never changes the ASK default or calls a paid inference service.
The 500-example prototype is synthetic and automatically checked. Agricultural
expert and native-speaker review remain necessary before production use.

## Prepare the CPU environment

Run from the repository root in PowerShell with Python 3.12.

```powershell
python -m venv tmp/agri-training-env
$py = './tmp/agri-training-env/Scripts/python.exe'
& $py -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
& $py -m pip install -r tools/agri_finetune/requirements-cpu.txt
& $py -m tools.agri_finetune.dataset_validate
& $py -m unittest discover -s tools/agri_finetune -t . -p 'test_*.py'
```

Download the public [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
snapshot using the Hugging Face CLI. Review its Apache-2.0 license first.

```powershell
& './tmp/agri-training-env/Scripts/hf.exe' download Qwen/Qwen2.5-0.5B-Instruct `
  --revision 7ae557604adf67be50417f59c2c2f167def9a775 `
  --local-dir artifacts/models/Qwen2.5-0.5B-Instruct
Get-FileHash artifacts/models/Qwen2.5-0.5B-Instruct/model.safetensors -Algorithm SHA256
```

For checkpoint-compatible reproduction, copy the model files into a new clean
directory, excluding download metadata. Use that directory as `$base` in the
commands below.

```powershell
$download = 'artifacts/models/Qwen2.5-0.5B-Instruct'
$base = 'artifacts/models/Qwen2.5-0.5B-Instruct-clean'
if (Test-Path $base) { throw 'Choose a new clean directory or verify the existing one.' }
New-Item -ItemType Directory -Path $base | Out-Null
@('config.json','generation_config.json','LICENSE','merges.txt','model.safetensors',
  'README.md','tokenizer_config.json','tokenizer.json','vocab.json') | ForEach-Object {
  Copy-Item -LiteralPath (Join-Path $download $_) -Destination $base
}
```

The expected weight hash is `fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`.
Keep the snapshot unchanged throughout training and resume. The training identity
hashes every file in the directory, including any local download metadata. A
clean copy containing only model, tokenizer, config and license files is also
suitable. Ollama GGUF files cannot directly replace Transformers safetensors.

## Train and resume

```powershell
$base = 'artifacts/models/Qwen2.5-0.5B-Instruct-clean'
& $py -u -m tools.agri_finetune.train --base-model $base `
  --train-file tools/agri_finetune/data/prototype_v1/train.jsonl `
  --eval-file tools/agri_finetune/data/prototype_v1/validation.jsonl `
  --output-dir artifacts/agri-qwen-new --cpu --cpu-threads 2 `
  --base-dtype float32 --gradient-checkpointing --batch-size 1 `
  --accumulation 1 --max-length 128 --steps 360 --checkpoint-every 30
```

Output and checkpoint directories must be new. For recovery, repeat the same command and
append `--resume-from artifacts/agri-qwen-new.checkpoints/step-000030` using
the latest complete checkpoint. Only load checkpoints you created and trust.
The trainer verifies model, data, settings and environment identity.

The local machine's bfloat16 matrix operations were much slower than float32.
Float32 uses more RAM. Monitor available memory and use a smaller model or an
authorized free GPU environment if the machine cannot fit the workload. Training
is offline, with remote model code disabled. The original 14/4 examples remain
available for smoke tests.

## Evaluate

```powershell
& $py -m tools.agri_finetune.evaluate --base-model $base `
  --adapter artifacts/agri-qwen-new `
  --train-file tools/agri_finetune/data/prototype_v1/train.jsonl `
  --eval-file tools/agri_finetune/data/prototype_v1/test.jsonl `
  --device cpu --base-dtype float32 --cpu-threads 2 --limit 80 `
  --max-new-tokens 64 --output artifacts/agri-qwen-eval.json
```

Run the annotated challenge set separately with
`--eval-file tools/agri_finetune/data/challenges_v1.jsonl` and a new output
path. Scores are heuristic and require human verification. Do not use held-out
results to tune the model. See the reports below for the actual run and gates.

## Reports and integration

- [Dataset](AGRICULTURAL_DATASET_REPORT.md) and [source registry](AGRICULTURAL_SOURCE_REGISTRY.md)
- [Model selection](MODEL_SELECTION_REPORT.md) and [training](TRAINING_REPORT.md)
- [Evaluation](MODEL_EVALUATION_REPORT.md)
- [Ollama preparation](OLLAMA_MODEL_INTEGRATION.md) and [ASK selection](ASK_MODEL_INTEGRATION.md)
- [Readiness](PRODUCTION_READINESS_REPORT.md)
- [Phase 2 grounded continuation](PHASE_2_GROUNDED_CONTINUATION.md)

The optional `merge` command checks the adapter against a trusted checkpoint and
compares next-token logits before publishing a new local safetensors directory.
It does not register or serve the model. Register a candidate only after
independent quality and security review. Keep the current ASK default and
deterministic fallback intact.

## Phase 3 independent runtime

See [Phase 3 readiness](PHASE_3_READINESS_REPORT.md) for the local experiment, evaluation and promotion decision. The experimental adapter remains unpromoted.

## Free Colab TPU experiment

The [TPU training report](TPU_TRAINING_REPORT.md) records the Mistral 7B LoRA run, its limitations and the steps to reproduce it using `tools/agri_finetune/agroverse_mistral_tpu.ipynb`. The candidate remains unpromoted.
