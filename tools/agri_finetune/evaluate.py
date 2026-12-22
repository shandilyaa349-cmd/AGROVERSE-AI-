"""Compare a local causal LM and its PEFT LoRA adapter on held-out JSONL examples.

Records require question and answer strings. Optional fields include evidence,
required_facts and forbidden_claims (lists of strings), output_schema (a typed
JSON Schema subset), and expected_tool (name and arguments). Evidence is appended
to the user prompt for both runs. See eval_metrics.py for scoring details.
"""
import argparse
import contextlib
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

from .eval_metrics import read_eval, score_output, strict_json, summarize
from .native_tools import native_metadata, native_prompt, score_native

HERE = Path(__file__).resolve().parent
LIMITATIONS = [
    "All quality scores are heuristics. Word overlap and phrase matching cannot establish truth, "
    "entailment, negation, citation validity, or absence of hallucinations. Numeric checks match literal "
    "numbers without units or context.",
    "Schema checks cover only the documented subset and require a standalone JSON response. "
    "Tool calls are compared to one expected name and exact arguments; no tools are executed.",
    "Evidence recall checks only annotated phrases also present in supplied evidence. "
    "Unannotated metrics are omitted. Human review and a larger independent set are needed.",
    "Latency includes generation only, with no warmup. Order alternates by example. "
    "Memory peaks are process-wide RSS or CUDA allocator measurements, not isolated model sizes.",
]


def select_subset(rows, limit, seed):
    """Sample reproducibly, balancing categories when all rows have labels."""
    indexed = [dict(row, source_index=i) for i, row in enumerate(rows)]
    if len(indexed) <= limit:
        return indexed, "all"
    rng = random.Random(seed)
    if not all(row.get("category") for row in indexed):
        return rng.sample(indexed, limit), "random"
    groups = {}
    for row in indexed:
        groups.setdefault(row["category"], []).append(row)
    names = sorted(groups)
    rng.shuffle(names)
    for group in groups.values():
        rng.shuffle(group)
    selected = []
    while len(selected) < limit and names:
        remaining = []
        for name in names:
            if len(selected) == limit:
                break
            selected.append(groups[name].pop())
            if groups[name]:
                remaining.append(name)
        names = remaining
    return selected, "category_balanced"


def prompt_text(tokenizer, row):
    question = row["question"].strip()
    if row.get("evidence"):
        question += "\n\nEvidence:\n" + "\n".join(row["evidence"])
    if getattr(tokenizer, "chat_template", None):
        return tokenizer.apply_chat_template(
            [{"role": "user", "content": question}], tokenize=True, add_generation_prompt=True
        )
    return tokenizer.encode("Question: " + question + "\nAnswer:", add_special_tokens=True)


def peak_rss_bytes():
    """Return process high-water RSS where available, including on Windows."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in (
                        "peak_ws", "ws", "peak_paged", "paged", "peak_nonpaged", "nonpaged",
                        "pagefile", "peak_pagefile"
                    )
                ]

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return counters.peak_ws
            return None
        import resource
        import sys
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == "darwin" else peak * 1024)
    except (ImportError, OSError, AttributeError):
        return None


def generate_one(torch, model, tokenizer, ids, device, max_new_tokens, adapter_enabled, native=False):
    context = contextlib.nullcontext() if adapter_enabled else model.disable_adapter()
    cuda = device.type == "cuda"
    inputs = torch.tensor([ids], dtype=torch.long, device=device)
    mask = torch.ones_like(inputs)
    with context, torch.inference_mode():
        if cuda:
            torch.cuda.synchronize(device)
            torch.cuda.reset_peak_memory_stats(device)
        start = time.perf_counter()
        generated = model.generate(
            input_ids=inputs, attention_mask=mask, max_new_tokens=max_new_tokens,
            do_sample=False, num_beams=1, num_return_sequences=1,
            pad_token_id=tokenizer.pad_token_id, use_cache=True,
        )
        if cuda:
            torch.cuda.synchronize(device)
        elapsed = time.perf_counter() - start
        cuda_peak = torch.cuda.max_memory_allocated(device) if cuda else None
    tokens = generated[0, len(ids):].tolist()
    if native:
        # Preserve Qwen tool delimiters even if the tokenizer marks them special.
        eos = getattr(model.generation_config, "eos_token_id", None)
        stop_ids = set(eos if isinstance(eos, (list, tuple)) else [eos])
        stop_ids.update((tokenizer.eos_token_id, tokenizer.pad_token_id))
        decoded_tokens = tokens.copy()
        while decoded_tokens and decoded_tokens[-1] in stop_ids:
            decoded_tokens.pop()
        text = tokenizer.decode(decoded_tokens, skip_special_tokens=False, clean_up_tokenization_spaces=False)
    else:
        text = tokenizer.decode(tokens, skip_special_tokens=True)
    return {"text": text.strip(),
            "generated_tokens": len(tokens), "latency_seconds": elapsed,
            "tokens_per_second": len(tokens) / elapsed if elapsed else None,
            "cuda_peak_allocated_bytes": cuda_peak, "process_peak_rss_bytes": peak_rss_bytes(),
            "at_token_limit": len(tokens) == max_new_tokens}


def run_model(args, rows):
    # No Hub requests or remote model code, including when adapter metadata names a remote base.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        raise SystemExit("Install the optional local fine-tuning requirements in a separate environment.") from exc

    device = torch.device("cuda:0" if args.device == "auto" and torch.cuda.is_available() else
                          "cpu" if args.device == "auto" else args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA was requested but is unavailable")
    if device.type == "cpu":
        torch.set_num_threads(args.cpu_threads)
    dtype = {"float32": torch.float32, "bfloat16": torch.bfloat16}[args.base_dtype]
    base = str(args.base_model.resolve())
    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True, trust_remote_code=False)
    if tokenizer.pad_token_id is None:
        if tokenizer.eos_token_id is None:
            raise ValueError("Tokenizer needs a padding or EOS token")
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        base, local_files_only=True, trust_remote_code=False, use_safetensors=True, torch_dtype=dtype
    )
    if args.baseline_adapter:
        model = PeftModel.from_pretrained(model, str(args.adapter.resolve()), adapter_name="candidate",
                                         local_files_only=True, is_trainable=False)
        model.load_adapter(str(args.baseline_adapter.resolve()), adapter_name="comparison",
                           local_files_only=True, is_trainable=False)
    else:
        model = PeftModel.from_pretrained(model, str(args.adapter.resolve()), local_files_only=True, is_trainable=False)
    model = model.to(device).eval()
    config = model.config
    context_limit = getattr(config, "max_position_embeddings", None) or getattr(config, "n_positions", None)
    native = args.format == "v2"
    prompts = [native_prompt(tokenizer, row) if native else prompt_text(tokenizer, row) for row in rows]
    for i, ids in enumerate(prompts):
        if not ids or len(ids) > args.max_input_tokens:
            raise ValueError(f"Example {i + 1} exceeds the input token limit or is empty")
        if isinstance(context_limit, int) and len(ids) + args.max_new_tokens > context_limit:
            raise ValueError(f"Example {i + 1} exceeds the model context window with generation budget")

    results = {"baseline": [], "adapter": []}
    for i, (row, ids) in enumerate(zip(rows, prompts)):
        for name in (("baseline", "adapter") if i % 2 == 0 else ("adapter", "baseline")):
            if args.baseline_adapter:
                model.set_adapter("candidate" if name == "adapter" else "comparison")
            result = generate_one(torch, model, tokenizer, ids, device, args.max_new_tokens,
                                  bool(args.baseline_adapter) or name == "adapter", native=native)
            result.update({"example_index": i, "source_index": row["source_index"], "input_tokens": len(ids),
                           "scores": (score_native if native else score_output)(result["text"], row)})
            if native:
                result["category"] = row.get("category", "uncategorized")
            results[name].append(result)
        print(f"Evaluated {i + 1}/{len(rows)} examples", file=sys.stderr, flush=True)
    return results, str(device)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-model", type=Path, required=True, help="Local base model directory")
    parser.add_argument("--adapter", type=Path, required=True, help="Local PEFT adapter directory")
    parser.add_argument("--baseline-adapter", type=Path,
                        help="Compare against this local LoRA adapter instead of the unadapted base")
    parser.add_argument("--eval-file", type=Path, default=HERE / "data/eval.jsonl")
    parser.add_argument("--format", choices=("v1", "v2"), default="v1", help="v2 uses native Qwen tool prompts and scoring")
    parser.add_argument("--train-file", type=Path, help="Optional training split for overlap checks")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda:0"), default="auto")
    parser.add_argument("--base-dtype", choices=("float32", "bfloat16"), default="float32",
                        help="Local base model weight dtype")
    parser.add_argument("--cpu-threads", type=int, choices=range(1, 257), default=2, metavar="1..256",
                        help="PyTorch intra-op threads when using CPU")
    parser.add_argument("--max-input-tokens", type=int, choices=range(1, 8193), default=512, metavar="1..8192")
    parser.add_argument("--max-new-tokens", type=int, choices=range(1, 2049), default=128, metavar="1..2048")
    parser.add_argument("--limit", type=int, choices=range(1, 10001), default=100, metavar="1..10000")
    parser.add_argument("--seed", type=int, default=42, help="Subset sampling seed")
    parser.add_argument("--output", type=Path, help="New JSON report file; defaults to stdout")
    parser.add_argument("--validate-only", action="store_true", help="Validate records and paths without loading models")
    args = parser.parse_args()
    try:
        rows = read_eval(args.eval_file)
        if args.format == "v2":
            for index, row in enumerate(rows, 1):
                try:
                    native_metadata(row)
                except ValueError as exc:
                    raise ValueError(f"Invalid v2 example {index}: {exc}") from exc
        train_file = args.train_file
        if train_file is None and args.eval_file.resolve() == (HERE / "data/eval.jsonl").resolve():
            train_file = HERE / "data/train.jsonl"
        if train_file:
            from .data import read_examples, validate_splits
            validate_splits(read_examples(train_file), rows)
        if not args.base_model.is_dir() or not (args.base_model / "config.json").is_file():
            raise ValueError("Base model must be a local directory with config.json")
        for adapter in (args.adapter, args.baseline_adapter):
            if adapter is None:
                continue
            if not (adapter / "adapter_config.json").is_file() or not (adapter / "adapter_model.safetensors").is_file():
                raise ValueError("Adapter directory must contain adapter_config.json and adapter_model.safetensors")
            adapter_config = strict_json((adapter / "adapter_config.json").read_text(encoding="utf-8"))
            if (not isinstance(adapter_config, dict) or adapter_config.get("peft_type") != "LORA"
                    or adapter_config.get("bias", "none") != "none"):
                raise ValueError("Use a LoRA adapter with bias=none")
        if args.output and args.output.exists():
            raise ValueError("Output already exists; choose a new report path")
        dataset_size = len(rows)
        rows, sampling = select_subset(rows, args.limit, args.seed)
        if args.validate_only:
            print(json.dumps({"validated": True, "examples": len(rows), "split_checked": bool(train_file),
                              "sampling": sampling, "seed": args.seed}))
            return
        results, device = run_model(args, rows)
        report = {"base_model": str(args.base_model.resolve()), "adapter": str(args.adapter.resolve()),
                  "baseline_adapter": str(args.baseline_adapter.resolve()) if args.baseline_adapter else None,
                  "evaluation_sha256": hashlib.sha256(args.eval_file.read_bytes()).hexdigest(),
                  "training_sha256": hashlib.sha256(train_file.read_bytes()).hexdigest() if train_file else None,
                  "examples": len(rows), "split_checked": bool(train_file), "device": device,
                  "sampling": sampling, "seed": args.seed, "dataset_size": dataset_size,
                  "format": args.format,
                  "category_counts": dict(Counter(row.get("category", "uncategorized") for row in rows)),
                  "base_dtype": args.base_dtype, "cpu_threads": args.cpu_threads if device == "cpu" else None,
                  "max_input_tokens": args.max_input_tokens, "max_new_tokens": args.max_new_tokens,
                  "limitations": LIMITATIONS, "results": results,
                  "summary": {name: summarize(items) for name, items in results.items()}}
        for name, items in results.items():
            report["summary"][name]["mean_latency_seconds"] = sum(x["latency_seconds"] for x in items) / len(items)
            report["summary"][name]["max_process_peak_rss_bytes"] = max(
                (x["process_peak_rss_bytes"] for x in items if x["process_peak_rss_bytes"] is not None), default=None
            )
            report["summary"][name]["max_cuda_peak_allocated_bytes"] = max(
                (x["cuda_peak_allocated_bytes"] for x in items if x["cuda_peak_allocated_bytes"] is not None), default=None
            )
        differences = []
        for baseline, adapter in zip(results["baseline"], results["adapter"]):
            common = baseline["scores"].keys() & adapter["scores"].keys()
            differences.append({"scores": {key: float(adapter["scores"][key]) - float(baseline["scores"][key])
                for key in sorted(common) if baseline["scores"][key] is not None and adapter["scores"][key] is not None}})
        report["paired_adapter_minus_baseline"] = summarize(differences)
        if args.format == "v2":
            report["category_summary"] = {
                name: {category: summarize([x for x in items if x["category"] == category])
                       for category in sorted({x["category"] for x in items})}
                for name, items in results.items()
            }
        output = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        if args.output:
            with args.output.open("x", encoding="utf-8") as target:
                target.write(output + "\n")
        else:
            print(output)
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
