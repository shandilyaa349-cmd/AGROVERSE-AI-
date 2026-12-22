"""Local CPU benchmark. No model downloads or remote requests.

Run each runtime in a separate process to avoid retaining both models.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = (
    "What is 30 tonnes minus 20 tonnes? Reply briefly.",
    "Convert 2500 kilograms of rice to tonnes. Reply briefly.",
    "A synthetic lot has 100 bags. How many bags are 10 percent?",
)


def working_set(pid: int) -> int:
    if os.name != "nt":
        try:
            return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, IndexError):
            return 0
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peak_ws", "ws", "peak_paged", "paged",
                                                "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    handle = kernel.OpenProcess(0x1000 | 0x0010, False, pid)
    if not handle:
        return 0
    try:
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.ws
        return 0
    finally:
        kernel.CloseHandle(handle)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", choices=("native", "transformers"), required=True)
    parser.add_argument("--model", type=Path, help="Local merged Transformers model directory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    peak = 0
    stop = threading.Event()
    child = [None]

    def sample() -> None:
        nonlocal peak
        while not stop.wait(0.1):
            peak = max(peak, working_set(os.getpid()) + (working_set(child[0]) if child[0] else 0))

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    started = time.monotonic()
    rows = []
    concurrent_results = []
    runtime = None
    try:
        if args.runtime == "native":
            sys.path.insert(0, str(ROOT / "backend"))
            from app.trade_ai.ask.native_runtime import MODEL, runtime

            runtime.start()
            child[0] = runtime._process.pid

            def generate(prompt):
                first = []
                begin = time.monotonic()
                answer, tokens = runtime.generate(MODEL, [{"role": "user", "content": prompt}], 32,
                    on_delta=lambda _: first.append(time.monotonic()) if not first else None)
                return {"seconds": time.monotonic() - begin, "first_seconds": first[0] - begin if first else None,
                        "tokens": tokens, "answer": answer}
        else:
            if not args.model or not args.model.is_dir():
                parser.error("A local --model directory is required")
            os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2",
                              MKL_NUM_THREADS="2", HF_HUB_DISABLE_TELEMETRY="1")
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            torch.set_num_threads(2)
            tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
            model = AutoModelForCausalLM.from_pretrained(args.model, local_files_only=True).eval()

            def generate(prompt):
                begin = time.monotonic()
                inputs = tokenizer.apply_chat_template([{"role": "user", "content": prompt}],
                                                       return_tensors="pt", return_dict=True)
                with torch.inference_mode():
                    output = model.generate(**inputs, max_new_tokens=32, do_sample=False)
                generated = output[0, inputs["input_ids"].shape[-1]:]
                return {"seconds": time.monotonic() - begin, "first_seconds": None, "tokens": len(generated),
                        "answer": tokenizer.decode(generated, skip_special_tokens=True)}

        startup = time.monotonic() - started
        for prompt in PROMPTS:
            rows.append(generate(prompt))
        if args.runtime == "native":
            def attempt(prompt):
                try:
                    return {"ok": True, **generate(prompt)}
                except RuntimeError as exc:
                    return {"ok": False, "error": str(exc)}

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                concurrent_results = list(pool.map(attempt, PROMPTS[:2]))
    finally:
        if runtime:
            runtime.close()
        stop.set()
        sampler.join(timeout=2)
    times = sorted(row["seconds"] for row in rows)
    report = {"runtime": args.runtime, "conditions": "CPU, 2 threads, 32 max new tokens, 3 synthetic prompts",
              "startup_seconds": startup, "mean_seconds": sum(times) / len(times),
              "p95_seconds": times[math.ceil(0.95 * len(times)) - 1],
              "peak_sampled_working_set_bytes": peak, "requests_per_second": len(times) / sum(times),
              "rows": rows, "concurrency_two": concurrent_results,
              "notes": "Working sets are summed and sampled. Native token usage includes prompt tokens. Small sample."}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in {"rows", "concurrency_two"}}))


if __name__ == "__main__":
    main()
