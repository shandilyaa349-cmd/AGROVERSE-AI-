# Agricultural model selection

## Local constraints

The Windows host reports 8,204,412 KiB total visible RAM, an Intel i3-7100T
with 2 cores / 4 logical processors, and Intel HD Graphics 630. No NVIDIA GPU
was detected. Available physical RAM varied between 1.2 and 1.7 GB during the
audit. Drive D had approximately 813 GB free. CPU training is constrained by
memory pressure and may page heavily. The installed Ollama client reported
0.40.21. An isolated loopback server was started and stopped for the later
compatibility test.

## Candidates

- [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
  advertises Apache-2.0, Transformers support and a 988,097,824-byte
  safetensors weight file. Selected for size, public access and multilingual
  capability. Pin revision `7ae557604adf67be50417f59c2c2f167def9a775`.
  Weight SHA-256 is `fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe`.
  Verify language quality on the held-out tests. Model size alone does not
  establish suitability for agricultural reasoning.
- [Llama 3.2 1B Instruct](https://huggingface.co/meta-llama/Llama-3.2-1B-Instruct)
  uses the Llama 3.2 license and gated access. It is larger and requires
  accepting the applicable terms. It was not downloaded or tested.

Ollama GGUF files cannot be passed directly to the Transformers/PEFT training
loader. Use a compatible local Transformers safetensors snapshot and tokenizer.
The selected Qwen model is a candidate for local evaluation, not a validated
replacement for the existing default model.

## Environment

Python 3.12.10, PyTorch 2.6.0+cpu, Transformers 4.57.6, Accelerate 1.16.0,
PEFT 0.17.1, safetensors 0.8.0 and tokenizers 0.22.2 were used in the isolated
training environment. See [training report](TRAINING_REPORT.md) for measured
results and [fine-tuning guide](AGRICULTURAL_FINE_TUNING.md) for commands.
