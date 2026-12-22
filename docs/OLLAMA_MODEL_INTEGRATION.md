# Local Ollama model preparation

The [v3 continuation](PHASE_2_GROUNDED_CONTINUATION.md) includes its isolated
GGUF import and runtime results. It remains unpromoted.

This is an opt-in procedure. No model is bundled or automatically selected.
The local Phase 2 candidate was tested in an isolated Ollama store and failed
the quality gate. Keep it out of ASK until a reviewed candidate passes.

The v2 continuation also loaded successfully in the isolated test store. Its
merge passed a single next-token comparison with maximum absolute logit
difference 0.00002003. The converted GGUF is
`artifacts/agri-qwen-grounded-v2-f16.gguf`, SHA-256
`dcef617e278f160f60d2e80b70a17e226ace40f1ea1f4475094fdf07e9a9084d`.
The isolated tag `agri-qwen-eval:v2` had manifest digest
`295f4441e9c1befdc56fd84ab7c549dcccb1d38980ec2b158d8b71b905a0f86c`.
Two synthetic native tool proposals matched, and two grounded questions omitted
the required quantity. The existing ASK client also returned an incorrect
answer for a 30-tonne request with 20 tonnes allocated. No tools were executed.
The test server was stopped and the normal Ollama store was left untouched.

## Compatibility

- A PEFT LoRA checkpoint contains adapter weights and configuration and needs
  the exact base model and revision used for training. Record the tokenizer,
  base revision, adapter hash, license and evaluation results.
- Ollama's current API source marks LoRA adapters deprecated and unsupported.
  The current import guide documents full Safetensors and GGUF imports. Do not
  assume a Qwen2.5 PEFT adapter can be loaded with `ADAPTER`. Older releases
  and examples may expose that directive, with version and architecture limits.
  The Qwen2.5 catalog entry establishes availability of catalog models only.
- Prefer an externally merged full model. For a mergeable LoRA, load the exact
  original base and adapter using PEFT, merge with `merge_and_unload`, and save
  the full model and matching tokenizer to a new directory. Check the PEFT
method and precision constraints first. The local `merge` command performs
the merge and checks a synthetic next-token logit comparison.
- Convert the merged directory with a compatible, pinned llama.cpp converter
  and optionally quantize with its tools. Validate tokenizer, chat template,
  stop tokens and output quality after conversion. Ollama does not quantize
  GGUF during import. A standalone merged GGUF is the supported preparation
  path here. Direct full Safetensors import is another Ollama option for
  supported architectures and versions, requiring separate validation.

References [Ollama import](https://docs.ollama.com/import),
[Modelfile](https://docs.ollama.com/modelfile),
[Ollama API source](https://github.com/ollama/ollama/blob/main/api/types.go),
[Qwen2.5 catalog](https://ollama.com/library/qwen2.5),
[PEFT checkpoint format](https://huggingface.co/docs/peft/developer_guides/checkpoint),
[PEFT LoRA](https://huggingface.co/docs/peft/developer_guides/lora),
[llama.cpp](https://github.com/ggml-org/llama.cpp).

## Phase 2 compatibility test

Ollama 0.40.21 rejected direct Qwen2 safetensors import with
`unsupported MLX architecture: model "Qwen2ForCausalLM"`. The trusted
checkpoint and exported LoRA tensors were checked and merged with
`tools.agri_finetune.merge`. The single synthetic next-token logit check
passed with maximum absolute difference 0.00002384. The merged model was
converted to F16 GGUF using llama.cpp commit
`50283ac0e2d0eb3ff3b7b12cbf24cb46ffad9abb`.

The GGUF SHA-256 is
`747458f502c979b86e8d34684cab9d40865a293b9f239cc40792405b268ca24b`.
An isolated loopback Ollama server imported it as `agri-qwen-eval:v1` and
returned completion and tools capabilities. A grounded prompt omitted the
quantity and citation, and a native tool request returned text without a tool
call. The isolated server was stopped after testing. The default Ollama store
and ASK routing were untouched. The requested `agroverse-agri-v1` tag was
not promoted because validation failed.

Reproduce the merge in a new directory with the matching trusted checkpoint.

```powershell
$py = './tmp/agri-training-smoke-venv/Scripts/python.exe'
& $py -m tools.agri_finetune.merge `
  --base-model artifacts/models/Qwen2.5-0.5B-Instruct-clean `
  --adapter artifacts/agri-qwen-v1 `
  --checkpoint artifacts/agri-qwen-v1.checkpoints/step-000360 `
  --output-dir artifacts/agri-qwen-merged-new --cpu-threads 2
```

The tested converter checkout and dependencies were `tmp/llama-cpp-agri`
at the commit above, numpy 2.2.6, sentencepiece 0.2.1, protobuf 4.25.8 and
PyYAML 6.0.3 installed under `tmp/agri-convert-deps`. Use a new output
path and keep network access disabled during conversion.

```powershell
$env:PYTHONPATH = (Resolve-Path 'tmp/agri-convert-deps').Path
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
& $py tmp/llama-cpp-agri/convert_hf_to_gguf.py artifacts/agri-qwen-merged-new `
  --outfile artifacts/agri-qwen-new-f16.gguf --outtype f16
```

Restore the environment variables after conversion. Keep the model private
and repeat evaluation after conversion before any approved registration.

For the isolated v2 test, use the same merge and conversion procedure with
`artifacts/agri-qwen-grounded-v2`, its `step-000080` checkpoint and a new
merged directory. After an operator starts a separate loopback-only Ollama
server with its own `OLLAMA_MODELS` directory, probe an already installed local
tag using the synthetic fixture runner below. The runner never creates tags or
executes tools. Its checks do not approve serving.

```powershell
& $py -m tools.agri_finetune.ollama_probe --model agri-qwen-eval:v2 `
  --port 11435 --output artifacts/agri-ollama-probe-new.json
```

## Prepare without contacting Ollama

From `backend`, use the existing Python environment. Substitute the actual
evaluated file and its independently recorded SHA-256. The command checks the
file header and hash and prints a Modelfile. It does not verify the architecture,
merge provenance or model quality.

```powershell
$python = "./.venv/Scripts/python.exe"
& $python -m app.trade_ai.ask.ollama_model prepare --gguf "D:/models/merged.gguf" --sha256 "<64 hex characters>"
```

After checking the output, save it as a UTF-8 Modelfile in a new local directory.
Only an operator with authorization should run `ollama create agri-ask:eval-01
-f <Modelfile>` against the intended local server. Choose a new, unused tag.
Creating a tag changes the Ollama store and can overwrite an existing tag.
Do not use an existing default tag. No create command is run by the tool.

## Inspect an installed candidate

The health command explicitly contacts a loopback HTTP endpoint, reads
`/api/tags` and `/api/show`, and rejects remote-backed metadata. It reports the
Ollama manifest digest, which differs from the GGUF file hash. It does not
run inference or establish model quality. It ignores proxy environment settings
and does not follow redirects.

```powershell
& $python -m app.trade_ai.ask.ollama_model health --model agri-ask:eval-01 --url http://127.0.0.1:11434
# Optional after recording the manifest digest
& $python -m app.trade_ai.ask.ollama_model health --model agri-ask:eval-01 --manifest-sha256 "<64 hex characters>"
```

Use a fresh tag for each artifact. A metadata check is a point-in-time check
and does not pin subsequent ASK requests to that digest. Perform local
inference and ASK evaluations separately before selection. See
[ASK model integration](ASK_MODEL_INTEGRATION.md) for selection and rollback.
