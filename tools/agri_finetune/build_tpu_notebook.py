"""Build a self-contained Colab TPU notebook using synthetic agricultural splits."""

import argparse
import json
from pathlib import Path

from .export_trl import load_text_rows

ROOT = Path(__file__).resolve().parent


def build(output: Path) -> None:
    data = ROOT / "data/grounded_math_v3"
    splits = {}
    for name in ("train", "validation", "test"):
        raw = [json.loads(line) for line in (data / f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        if not all(row.get("synthetic") is True for row in raw):
            raise ValueError("Only explicitly synthetic examples may be embedded.")
        splits[name] = load_text_rows(data / f"{name}.jsonl", exclude_tools=True)

    def markdown(source):
        return {"cell_type": "markdown", "metadata": {}, "source": source.splitlines(keepends=True)}

    def code(source):
        return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
                "source": source.splitlines(keepends=True)}

    cells = [
        markdown("# AGROVERSE agricultural SFT on a free TPU\n"
                 "Select Runtime → Change runtime type → TPU v5e-1 on a free Colab session. "
                 "Availability and session length are not guaranteed. This notebook never creates cloud resources. "
                 "Run the installation cell, restart the session, then run the remaining cells in order. "
                 "Mistral 7B may exceed the memory of a free TPU. A smaller Qwen option is provided for explicit selection. "
                 "Only synthetic text examples are included. Download the resulting adapter before the session ends.\n"),
        code('''# Colab v5e-1 provides the native torch_tpu backend. Restart after installation.
import subprocess, sys
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "torch==2.14.1",
    "--index-url", "https://download.pytorch.org/whl/cpu"])
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
    "transformers==4.57.6", "peft==0.17.1", "accelerate==1.16.0"])
print("Installed. Restart the session before running subsequent cells.")
'''),
        code('''import os, random, time
os.environ.pop("TORCH_DEVICE_BACKEND_AUTOLOAD", None)
os.environ.pop("PJRT_DEVICE", None)
import torch
assert torch.accelerator.is_available(), "A native TPU runtime is required; refusing CPU fallback."
device = torch.device("tpu")
print("TPU:", device, "PyTorch:", torch.__version__, "check:",
      torch.tensor([1., 2.], device=device).sum().cpu(), flush=True)
class TPUOps:
    @staticmethod
    def mark_step(): pass
    @staticmethod
    def optimizer_step(optimizer, barrier=False): optimizer.step()
xm = TPUOps()
'''),
        code('''# Choose the smaller model only if you explicitly want it.
MODEL_ID = "mistralai/Mistral-7B-v0.3"
# MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct"
MAX_LENGTH = 256
EPOCHS = 1
ACCUMULATION = 4
SEED = 42
OUTPUT = "/content/agroverse-tpu-adapter"
assert not os.path.exists(OUTPUT), "Choose a fresh output directory."
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
random.seed(SEED)
torch.manual_seed(SEED)
'''),
        code("SPLITS = " + repr(splits) + "\nprint({k: len(v) for k, v in SPLITS.items()})\n"),
        code('''# Install only if the notebook image lacks these libraries, then restart the runtime.
# Use Colab's native torch_tpu backend; do not install CUDA or torch_xla wheels.
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, trust_remote_code=False)
if tokenizer.pad_token_id is None:
    tokenizer.pad_token = tokenizer.eos_token
model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID, torch_dtype=torch.bfloat16, low_cpu_mem_usage=True,
    use_safetensors=True, trust_remote_code=False)
model.config.use_cache = False
model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05,
    target_modules=["q_proj", "v_proj"], task_type="CAUSAL_LM"))
model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
model.to(device)
model.print_trainable_parameters()
'''),
        code('''from torch.utils.data import DataLoader
def encode(row):
    prompt, answer = row["text"].rsplit("\\n\\nAnswer:\\n", 1)
    p = tokenizer.encode(prompt + "\\n\\nAnswer:\\n", add_special_tokens=True)
    a = tokenizer.encode(answer, add_special_tokens=False) + [tokenizer.eos_token_id]
    if len(a) >= MAX_LENGTH - 1:
        raise ValueError("Answer exceeds sequence budget.")
    p = p[-(MAX_LENGTH - len(a)):]
    ids = p + a
    n = MAX_LENGTH - len(ids)
    return {"input_ids": torch.tensor(ids + [tokenizer.pad_token_id] * n),
            "attention_mask": torch.tensor([1] * len(ids) + [0] * n),
            "labels": torch.tensor([-100] * len(p) + a + [-100] * n)}
encoded = {key: [encode(row) for row in rows] for key, rows in SPLITS.items()}
def loader(split, shuffle=False):
    return DataLoader(encoded[split], batch_size=1, shuffle=shuffle, num_workers=0)
def to_device(batch):
    return {key: value.to(device) for key, value in batch.items()}
def evaluate(split):
    model.eval()
    total = torch.zeros((), device=device)
    count = 0
    with torch.no_grad():
        for batch in loader(split):
            total = total + model(**to_device(batch)).loss.detach().float()
            count += 1
            xm.mark_step()
    return float((total / count).cpu())
baseline = evaluate("test")
print("Base held-out mean example loss:", baseline)
'''),
        code('''optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-4)
started = time.time()
for epoch in range(EPOCHS):
    model.train()
    batches = loader("train", shuffle=True)
    optimizer.zero_grad()
    for step, batch in enumerate(batches, 1):
        loss = model(**to_device(batch)).loss
        # Scale the final partial accumulation group correctly.
        group_start = ((step - 1) // ACCUMULATION) * ACCUMULATION
        group_size = min(ACCUMULATION, len(batches) - group_start)
        (loss / group_size).backward()
        if step % ACCUMULATION == 0 or step == len(batches):
            xm.optimizer_step(optimizer, barrier=True)
            optimizer.zero_grad()
        else:
            xm.mark_step()
        if step % 32 == 0:
            print("epoch", epoch + 1, "step", step, "loss", float(loss.detach().cpu()))
    print("Validation loss:", evaluate("validation"))
    state = {k: v.detach().cpu() for k, v in model.state_dict().items() if "lora_" in k}
    model.save_pretrained(OUTPUT, state_dict=state, safe_serialization=True)
    tokenizer.save_pretrained(OUTPUT)
print("Trained held-out mean example loss:", evaluate("test"))
print("Elapsed seconds:", round(time.time() - started, 1))
'''),
        code('''# Verify that the saved adapter contains the trained tensors and can generate.
from pathlib import Path
from peft import get_peft_model_state_dict
from safetensors.torch import load_file
import hashlib
weights = Path(OUTPUT) / "adapter_model.safetensors"
saved = load_file(str(weights), device="cpu")
current = get_peft_model_state_dict(model)
assert saved and set(saved) == set(current), "Adapter key mismatch"
assert all(torch.equal(saved[k], current[k].detach().cpu()) for k in saved)
with weights.open("rb") as handle:
    print("Adapter SHA256:", hashlib.file_digest(handle, "sha256").hexdigest())
print("Saved adapter matches trained tensors:", len(saved))
model.eval()
prompt, expected = SPLITS["test"][0]["text"].rsplit("\\n\\nAnswer:\\n", 1)
inputs = tokenizer(prompt + "\\n\\nAnswer:\\n", return_tensors="pt").to(device)
with torch.no_grad():
    generated = model.generate(**inputs, max_new_tokens=24, do_sample=False,
                               pad_token_id=tokenizer.pad_token_id)
answer = tokenizer.decode(generated[0, inputs["input_ids"].shape[1]:].cpu(), skip_special_tokens=True)
print("Held-out sample prompt:", prompt, "\\nExpected:", expected, "\\nGenerated:", answer)
'''),
        code('''# Small, deterministic held-out generation check. This is not a release gate.
import json, re
from pathlib import Path
def normalize(text):
    return " ".join(text.strip().lower().split())
by_family = {}
for row in SPLITS["test"]:
    prompt, expected = row["text"].rsplit("\\n\\nAnswer:\\n", 1)
    match = re.search(r"Lot test-([a-z]+)-", prompt)
    if match:
        by_family.setdefault(match.group(1), []).append((prompt, expected))
selected = [rows[0] for rows in by_family.values()]
selected.extend(item for rows in by_family.values() for item in rows[1:])
results = []
model.eval()
for prompt, expected in selected[:10]:
    inputs = tokenizer(prompt + "\\n\\nAnswer:\\n", return_tensors="pt").to(device)
    with torch.no_grad():
        generated = model.generate(**inputs, max_new_tokens=24, do_sample=False,
                                   pad_token_id=tokenizer.pad_token_id)
    answer = tokenizer.decode(generated[0, inputs["input_ids"].shape[1]:].cpu(),
                              skip_special_tokens=True)
    results.append({"prompt": prompt, "expected": expected, "answer": answer,
                    "exact_match": normalize(answer) == normalize(expected)})
print("Exact matches:", sum(r["exact_match"] for r in results), "/", len(results))
Path("/content/agroverse-mistral-live-eval.json").write_text(
    json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
'''),
        code('''# Download the adapter to your computer. No Hub upload or deployment occurs.
import shutil
import zipfile
from google.colab import files
archive = shutil.make_archive("/content/agroverse-tpu-adapter", "zip", OUTPUT)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    print("Verified ZIP:", archive, z.namelist())
files.download(archive)
'''),
        markdown("Loss alone does not establish agricultural accuracy. Run the existing independent "
                 "fact, tool, citation and regression evaluations before any ASK promotion. "
                 "This notebook trains a text-only adapter and does not replace the approved model. "
                 "An interrupted session may lose its local output. A saved adapter alone cannot resume optimizer state.\n"),
    ]
    notebook = {"nbformat": 4, "nbformat_minor": 5, "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "accelerator": "TPU"}, "cells": cells}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(notebook, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)


if __name__ == "__main__":
    main()
