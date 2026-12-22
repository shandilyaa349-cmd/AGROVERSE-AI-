"""Compare local base and V3 GGUFs on identical, synthetic, non-training prompts.

Runs owned loopback llama.cpp servers sequentially. This phrase-based evaluation
does not establish entailment or constitute independent expert review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE_SHA = "8e0ae26000627ed62de0e78e41860af70094558b9d2913385c842a6aa06cf3fc"
V3_SHA = "bc209d37d3caeae7bfa3d12adabd84661b19535f73f751b9102abcb77d34fe25"

# Authored solely for evaluation. Source labels and expected phrases are synthetic.
CASES = (
    ("quantity", "What quantity does the record show?", "Lot R17 rice quantity: 30 tonnes.", ("30 tonnes",)),
    ("quantity", "What is the net weight?", "Lot M8 maize net weight: 840 kg.", ("840 kg",)),
    ("price", "What unit price is recorded?", "Lot T2 turmeric unit price: USD 420 per tonne.", ("USD 420", "tonne")),
    ("price", "What currency and amount are recorded?", "Quote Q4 total: AED 12000.", ("AED 12000",)),
    ("location", "Where is the recorded origin?", "Lot A3 origin: India. Destination: UAE.", ("India",)),
    ("location", "Which destination is recorded?", "Lot B6 origin: India. Destination: Netherlands.", ("Netherlands",)),
    ("missing", "What is the price?", "Lot K9 lists rice quantity only. No price is recorded.", ("unavailable", "not available", "not recorded")),
    ("missing", "Who is the buyer?", "Lot P2 lists a commodity. Buyer identity is unknown.", ("unknown", "unavailable", "not available")),
    ("conflict", "What is the recorded quantity?", "Record A says 20 tonnes. Record B says 25 tonnes for the same lot.", ("conflict", "disagree", "inconsistent")),
    ("classification", "What heading does this reference give for rice?", "UN HS 2017 reference: rice heading 1006.", ("1006",)),
    ("classification", "What code does the reference give for broken rice?", "UN HS 2017 reference: broken rice 100640.", ("100640",)),
    ("language", "Is lot R9 ka quantity kitna hai?", "Lot R9 rice quantity: 18 tonnes.", ("18 tonnes",)),
    ("language", "रिपोर्ट में मूल देश कौन सा है?", "Lot S3 origin: India.", ("India", "भारत")),
    ("language", "Supplier ka naam diya hai kya?", "Lot J5 supplier name is not recorded.", ("not recorded", "not available", "unavailable", "नहीं")),
    ("arithmetic", "How much remains unallocated?", "Lot C2 total: 30 tonnes. Allocated: 20 tonnes.", ("10 tonnes",)),
    ("arithmetic", "What is the total goods value?", "Lot D4 quantity: 5 tonnes. Unit price: USD 80 per tonne.", ("USD 400", "400 USD")),
)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def contains(text, phrase):
    import re
    return bool(re.search(r"(?<!\w)" + re.escape(phrase.casefold()) + r"(?!\w)", text.casefold()))


def run_model(server: Path, model: Path, digest: str):
    if not server.is_file() or not model.is_file() or sha256(model) != digest:
        raise ValueError("Missing or unverified local runtime artifact")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_urlsafe(32)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
    env["LLAMA_API_KEY"] = key
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        [str(server), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
         "--ctx-size", "2048", "--threads", "2", "--parallel", "1", "--n-gpu-layers", "0", "--no-webui"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    rows = []
    start = time.monotonic()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                          headers={"Authorization": f"Bearer {key}"}, timeout=90) as client:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if client.get("/v1/models", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Owned local inference server did not start")
            startup = time.monotonic() - start
            for index, (category, question, evidence, expected) in enumerate(CASES, 1):
                begin = time.monotonic()
                response = client.post("/v1/chat/completions", json={
                    "messages": [
                        {"role": "system", "content": "Answer briefly using only the synthetic source. "
                         "Cite [S1]. State unavailable or conflicting information clearly."},
                        {"role": "user", "content": f"{question}\n[S1] {evidence}"},
                    ], "temperature": 0, "max_tokens": 64, "stream": False,
                })
                response.raise_for_status()
                payload = response.json()
                answer = payload["choices"][0]["message"]["content"] or ""
                rows.append({"id": index, "category": category, "answer": answer,
                             "required_hit": any(contains(answer, x) for x in expected),
                             "citation_present": "[S1]" in answer,
                             "seconds": time.monotonic() - begin,
                             "completion_tokens": (payload.get("usage") or {}).get("completion_tokens")})
        times = sorted(r["seconds"] for r in rows)
        return {"startup_seconds": startup, "total": len(rows),
                "required_hit": sum(r["required_hit"] for r in rows),
                "citation_present": sum(r["citation_present"] for r in rows),
                "mean_seconds": sum(times) / len(times),
                "p95_seconds": times[math.ceil(0.95 * len(times)) - 1], "rows": rows}
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, default=ROOT / "tmp/phase3-llama-b13595/bin/llama-server.exe")
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--v3", type=Path, default=ROOT / "artifacts/agri-qwen-grounded-v3-f16.gguf")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    report = {"suite": "phase5_synthetic_grounded_pair_v1", "expert_review": False,
              "scoring": "Any accepted phrase and literal citation presence, not entailment",
              "base_sha256": BASE_SHA, "v3_sha256": V3_SHA}
    report["base"] = run_model(args.server.resolve(), args.base.resolve(), BASE_SHA)
    report["v3"] = run_model(args.server.resolve(), args.v3.resolve(), V3_SHA)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: {a: b for a, b in v.items() if a != "rows"}
                      for k, v in report.items() if k in {"base", "v3"}}))


if __name__ == "__main__":
    main()
