"""Merge a trusted, locally trained LoRA into a new offline Safetensors model."""
import argparse
import json
import os
from pathlib import Path

from .checkpoint import (
    abort_publication,
    begin_publication,
    directory_hash,
    file_hash,
    finish_publication,
    read_manifest,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-model", required=True, type=Path)
    parser.add_argument("--adapter", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--cpu-threads", type=int, default=2, choices=range(1, 17))
    args = parser.parse_args()
    base, adapter, checkpoint, output = (p.resolve() for p in (
        args.base_model, args.adapter, args.checkpoint, args.output_dir
    ))
    if any(output == p or output in p.parents or p in output.parents for p in (base, adapter, checkpoint)):
        parser.error("Output must be separate from all inputs.")
    state = read_manifest(checkpoint)
    if state["identity"]["base_sha256"] != directory_hash(base):
        parser.error("Base model differs from the trusted checkpoint.")
    if file_hash(checkpoint / "adapter" / "adapter_config.json") != file_hash(adapter / "adapter_config.json"):
        parser.error("Adapter configuration differs from the trusted checkpoint.")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    from peft import PeftModel
    from safetensors.torch import load_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(args.cpu_threads)
    original = load_file(str(checkpoint / "adapter" / "adapter_model.safetensors"))
    exported = load_file(str(adapter / "adapter_model.safetensors"))
    if original.keys() != exported.keys() or any(not torch.equal(original[k], exported[k]) for k in original):
        parser.error("Adapter tensors differ from the trusted checkpoint.")
    del original, exported
    tokenizer = AutoTokenizer.from_pretrained(str(base), local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        str(base), local_files_only=True, trust_remote_code=False, use_safetensors=True,
        dtype=torch.float32, low_cpu_mem_usage=True,
    )
    model = PeftModel.from_pretrained(model, str(adapter), local_files_only=True).eval()
    tokens = tokenizer("Synthetic test: request a current rice quotation.", return_tensors="pt")
    with torch.inference_mode():
        before = model(**tokens).logits[:, -1, :].float().clone()
        merged = model.merge_and_unload(safe_merge=True).eval()
        after = merged(**tokens).logits[:, -1, :].float()
    difference = (before - after).abs().max().item()
    if not torch.allclose(before, after, atol=0.002, rtol=0.002):
        parser.error(f"Merged model failed the next-token logit check (max difference {difference}).")
    staging = begin_publication(output)
    try:
        merged.save_pretrained(staging, safe_serialization=True)
        tokenizer.save_pretrained(staging)
        (staging / "agri_merge_manifest.json").write_text(json.dumps({
            "base_sha256": state["identity"]["base_sha256"],
            "adapter_sha256": file_hash(adapter / "adapter_model.safetensors"),
            "checkpoint_step": state["step"], "max_logit_difference": difference,
            "verification": "single synthetic next-token comparison in float32",
        }, indent=2), encoding="utf-8")
        finish_publication(staging, output)
    except BaseException:
        abort_publication(staging, output)
        raise
    print(json.dumps({"output": str(output), "max_logit_difference": difference}))


if __name__ == "__main__":
    main()
