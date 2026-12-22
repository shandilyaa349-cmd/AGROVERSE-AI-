# Agricultural LoRA training report

The later [grounded continuation](PHASE_2_GROUNDED_CONTINUATION.md) records the
280-step grounded arithmetic run and its evaluation results.

## Scope

Training uses the public Qwen2.5-0.5B-Instruct safetensors snapshot and the
synthetic prototype in `tools/agri_finetune/data/prototype_v1/`. Model weights,
checkpoints and logs remain local under ignored `artifacts/`. See
[model selection](MODEL_SELECTION_REPORT.md) for the exact revision and hash.
No live trade data or paid inference is used.

## Reproduce the local environment

```powershell
python -m venv tmp/agri-training-env
$py = './tmp/agri-training-env/Scripts/python.exe'
& $py -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
& $py -m pip install -r tools/agri_finetune/requirements.txt
& ./tmp/agri-training-env/Scripts/hf.exe download Qwen/Qwen2.5-0.5B-Instruct `
  --revision 7ae557604adf67be50417f59c2c2f167def9a775 `
  --local-dir artifacts/models/Qwen2.5-0.5B-Instruct
Get-FileHash artifacts/models/Qwen2.5-0.5B-Instruct/model.safetensors -Algorithm SHA256
```

Check the hash against the selection report before training. The model is public
and requires no paid service. If access is restricted, stop and review the terms.
Training is offline after the snapshot is present. Use an output directory that
does not already exist. Checkpoints contain trusted local optimizer state and
must never be loaded from an untrusted source.

## Checkpoint recovery

Pass the same training arguments and `--resume-from` pointing to a complete
checkpoint under `OUTPUT.checkpoints/step-NNNNNN`. The loader verifies model,
dataset, environment and settings identities. Use a new output directory if the
previous output was already published. See the measured run below for the
specific command and limitations.

## Measured pretrained run

**Completed locally.** Qwen2.5-0.5B-Instruct at revision
`7ae557604adf67be50417f59c2c2f167def9a775` was trained on the 360-example
synthetic training split. A clean copy of the pinned snapshot was used.
Validation used the separate 60-example split. The 80-example test split was
reserved for generation evaluation.

| Setting | Value |
| --- | --- |
| Device | Windows CPU, 2 threads, float32 |
| PEFT | LoRA rank 8, alpha 16, dropout 0.05, all linear modules |
| Optimizer | AdamW, learning rate 0.0002 |
| Steps | 360, batch 1, accumulation 1, seed 42 |
| Sequence limit | 128 tokens, gradient checkpointing |
| Measured training and validation time | 1,182.51 seconds, excluding initial loading |
| Validation answer-token loss | 3.349297 before, 2.574045 after |
| Validation perplexity | 28.4827 before, 13.1188 after |
| Validation answer tokens | 2,351 |

The result is a decrease in teacher-forced validation loss. It does not
establish factual accuracy or a production quality improvement. The synthetic
families repeat templates and translations have automated review only.

The exported adapter is `artifacts/agri-qwen-v1/`. Its
`adapter_model.safetensors` SHA-256 is
`d7326e56645f11adb5fc30fa490b7a1191dbc9210225bed5decbe9059da892df`.
The final checkpoint is
`artifacts/agri-qwen-v1.checkpoints/step-000360/`. The adapter and optimizer
checkpoints are local and excluded from Git. The machine-readable run report
is `artifacts/agri-qwen-v1/evaluation.json`.

## Grounded v2 continuation

The v2 candidate warm-started from the v1 adapter with the same pinned base.
It used the [grounded v2 dataset](AGRICULTURAL_DATASET_V2_REPORT.md), native
Qwen tool formatting, float32 CPU, two threads, gradient checkpointing, batch 1,
accumulation 1, seed 42, learning rate 0.0002 and a 2,048-token limit.
The bounded run used 80 optimizer steps from the shuffled 160-example training
split, covering half an epoch. The separate 32-example validation split was
evaluated before and after. No held-out test examples were used for training.

Validation answer-token loss was 1.30349 before and 0.73563 after, with
perplexity 3.6821 and 2.0868 over 1,138 answer tokens. The starting point was
the v1 adapter, so the first measurement is not the unadapted base loss.
Elapsed training and validation time was 1,447.50 seconds excluding model load.
The exported adapter is `artifacts/agri-qwen-grounded-v2/`, SHA-256
`442854fa6f8b3a626437c028017c05c3c60845e5efe283d602d23e037500ec51`.
The final checkpoint is `artifacts/agri-qwen-grounded-v2.checkpoints/step-000080/`.
Both remain local and ignored by Git.

Selected observed console output follows.

```text
Training on cpu; 160 examples, 32 validation examples
Base validation loss: 1.3035
Optimizer step 10/80; loss 1.0243
Optimizer step 40/80; loss 0.4189
Optimizer step 60/80; loss 1.0737
Optimizer step 80/80; loss 0.0021
Checkpoint saved: artifacts/agri-qwen-grounded-v2.checkpoints/step-000080
Evaluating trained adapter
```

```powershell
$py = './tmp/agri-training-smoke-venv/Scripts/python.exe'
& $py -u -m tools.agri_finetune.train `
  --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean `
  --train-file tools/agri_finetune/data/grounded_v2/train.jsonl `
  --eval-file tools/agri_finetune/data/grounded_v2/validation.jsonl `
  --output-dir artifacts/agri-qwen-grounded-new `
  --cpu --cpu-threads 2 --base-dtype float32 --gradient-checkpointing `
  --batch-size 1 --accumulation 1 --max-length 2048 --steps 80 `
  --checkpoint-every 10 --warm-start-adapter artifacts/agri-qwen-v1 `
  --encoding qwen-tools
```

For recovery, repeat the same command with `--resume-from` and a complete
checkpoint directory. Use a new output path. The warm-start adapter is required
for identity verification. Validation loss alone does not approve serving.

```powershell
$py = './tmp/agri-training-smoke-venv/Scripts/python.exe'
& $py -u -m tools.agri_finetune.train `
  --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean `
  --train-file tools/agri_finetune/data/prototype_v1/train.jsonl `
  --eval-file tools/agri_finetune/data/prototype_v1/validation.jsonl `
  --output-dir artifacts/agri-qwen-v1 `
  --cpu --cpu-threads 2 --base-dtype float32 --gradient-checkpointing `
  --batch-size 1 --accumulation 1 --max-length 128 --steps 360 --checkpoint-every 30
```

Use a new output name when reproducing. The original clean snapshot contains
only the files listed in the model repository, excluding download metadata.
Checkpoint `manifest.json` records the complete directory hash
`4e783a1b5f8028676fcdc251790efbb0ec602fbe2a0e566ac5c85318f8e73b8d`.

### Selected console output

```text
Training on cpu; 360 examples, 60 validation examples
Base validation loss: 3.3493
Optimizer step 30/360; loss 4.6957
Checkpoint saved: artifacts/agri-qwen-v1.checkpoints/step-000030
Optimizer step 120/360; loss 0.0801
Optimizer step 240/360; loss 0.0962
Optimizer step 360/360; loss 0.1215
Checkpoint saved: artifacts/agri-qwen-v1.checkpoints/step-000360
Evaluating trained adapter
```

The earlier bfloat16 attempt was stopped before checkpointing. A one-thread
local matrix benchmark measured approximately 0.019 seconds for float32 and
1.467 seconds for bfloat16 on a 128×896 by 896×4864 multiplication. It ran
alongside the initial attempt and is not a full-model benchmark. Float32 was
chosen for the completed run despite its higher memory use.
