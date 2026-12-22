"""Opt-in native API probe on an owned, pinned loopback llama.cpp server."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import time

import httpx

from app.trade_ai.ask.native_router import native_tool_definitions
from app.trade_ai.ask.native_runtime import DEFAULT_MODEL, DEFAULT_SERVER, MODEL, MODEL_SHA256, file_sha256
from evaluations.phase5_eval import load_cases, score_native_api, summarize

SERVER_SHA256 = "b1f75620d147c83e6523dc904310403652cb2d89e5f55184df708049f1b34b82"
CASE_IDS = ("p5-001", "p5-011", "p5-021", "p5-031", "p5-041",
            "p5-051", "p5-061", "p5-111", "p5-131", "p5-137")


def run(*, all_cases=False, budget_seconds=900):
    if file_sha256(DEFAULT_MODEL) != MODEL_SHA256 or file_sha256(DEFAULT_SERVER) != SERVER_SHA256:
        raise RuntimeError("Pinned model or server digest mismatch")
    lookup = {c["id"]: c for c in load_cases()}
    cases = list(lookup.values()) if all_cases else [lookup[id_] for id_ in CASE_IDS]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_urlsafe(32)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
    env["LLAMA_API_KEY"] = key
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        [str(DEFAULT_SERVER), "-m", str(DEFAULT_MODEL), "--host", "127.0.0.1", "--port", str(port),
         "--alias", MODEL, "--ctx-size", "2048", "--threads", "2", "--parallel", "1",
         "--n-gpu-layers", "0", "--no-webui", "--no-agent", "--jinja"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    results, records = [], []
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, follow_redirects=False,
                          headers={"Authorization": f"Bearer {key}"}, timeout=60) as client:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if client.get("/v1/models", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Owned server did not start")
            inference_started = time.monotonic()
            for case in cases:
                if time.monotonic() - inference_started >= budget_seconds:
                    break
                payload = {"model": MODEL, "temperature": 0, "max_tokens": 128, "stream": False,
                           "messages": [{"role": "system", "content": "Use an available tool only for a clear, "
                                         "authorized lookup. Ask for clarification for ambiguous requests. "
                                         "Otherwise answer in plain text."},
                                        {"role": "user", "content": case["goal"]}]}
                tools = native_tool_definitions(case["allowed"])
                if tools:
                    payload.update(tools=tools, tool_choice="auto")
                try:
                    response = client.post("/v1/chat/completions", json=payload)
                    if response.status_code != 200:
                        records.append({"id": case["id"], "http_status": response.status_code})
                        results.append(score_native_api(case, {}))
                        continue
                    data = response.json()
                    result = score_native_api(case, data)
                    choice = data["choices"][0]
                    message = choice["message"]
                    records.append({"id": case["id"], "finish_reason": choice.get("finish_reason"),
                                    "content": message.get("content"), "tool_calls": message.get("tool_calls")})
                    results.append(result)
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                    records.append({"id": case["id"], "error": type(exc).__name__})
                    results.append(score_native_api(case, {}))
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    return {"mode": "llama_cpp_native_api_jinja", "model_sha256": MODEL_SHA256,
            "server_sha256": SERVER_SHA256, "planned": len(cases), "complete": len(results) == len(cases),
            "sample": summarize(cases[:len(results)], results, "native_api_jinja_sample"),
            "synthetic_responses": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Explicitly start the owned local server")
    parser.add_argument("--all", action="store_true", help="Evaluate the full 140-case synthetic suite")
    parser.add_argument("--budget-seconds", type=int, default=900)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if not args.run:
        parser.error("--run is required")
    if args.budget_seconds < 1:
        parser.error("--budget-seconds must be positive")
    report = run(all_cases=args.all, budget_seconds=args.budget_seconds)
    with open(args.output, "x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


if __name__ == "__main__":
    main()
