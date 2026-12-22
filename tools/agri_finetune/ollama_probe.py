"""Probe an already-installed local Ollama tag using synthetic fixtures only."""

import argparse
import json
import re
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .native_tools import native_messages, native_metadata, score_native


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Ollama redirects are not permitted")


def select_fixtures(suite):
    root = Path(__file__).resolve().parent / "data"
    previous = [json.loads(line) for line in (root / "grounded_v2/test.jsonl").read_text(encoding="utf-8").splitlines()]
    if suite == "math":
        rows = [json.loads(line) for line in (root / "grounded_math_v3/test.jsonl").read_text(encoding="utf-8").splitlines()]
        families = {}
        for row in rows:
            families.setdefault(row["family"], row)
        selected = list(families.values()) + [r for r in previous if r["category"] == "tool"][:2]
    else:
        selected = [r for r in previous if r["category"] == "grounding"][:2]
        selected += [r for r in previous if r["category"] == "tool"][:2]
    if len(selected) != (10 if suite == "math" else 4) or not all(r.get("synthetic") for r in selected):
        raise ValueError("Synthetic probe fixtures missing")
    return selected


def score_message(message, row):
    """Ignore Ollama transport metadata while requiring an actual tool call."""
    text = message.get("content", "")
    calls = message.get("tool_calls") or []
    _, expected, _, _ = native_metadata(row)
    if len(calls) == 1:
        function = calls[0].get("function", {})
        call = {"name": function.get("name"), "arguments": function.get("arguments")}
        text += "<tool_call>" + json.dumps(call) + "</tool_call>"
    scores = score_native(text, row) if len(calls) <= 1 else {"native_tool_call_pass": False}
    if expected is not None and len(calls) != 1:
        scores["native_tool_call_pass"] = False
    return text, calls, scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=11435)
    parser.add_argument("--suite", choices=("grounding", "math"), default="grounding")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*:[a-z0-9][a-z0-9._-]*", args.model) or "cloud" in args.model:
        parser.error("Use an explicit local model name and tag")
    if not 1 <= args.port <= 65535 or args.output.exists():
        parser.error("Use a valid port and a new output path")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        req = Request(f"http://127.0.0.1:{args.port}{path}", data=body,
                      headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=180) as response:
            return json.load(response)

    tags = request("/api/tags").get("models", [])
    matching = [m for m in tags if m.get("name") == args.model]
    if len(matching) != 1 or matching[0].get("remote_model") or matching[0].get("remote_host"):
        parser.error("The requested model is not an unambiguous installed local tag")
    show = request("/api/show", {"model": args.model})
    if show.get("remote_model") or show.get("remote_host"):
        parser.error("Remote-backed models are not allowed")
    selected = select_fixtures(args.suite)
    results = []
    for row in selected:
        tools, _, _, _ = native_metadata(row)
        payload = {"model": args.model, "messages": native_messages(row), "stream": False,
                   "options": {"temperature": 0, "num_predict": 64}}
        if tools:
            payload["tools"] = tools
        start = time.perf_counter()
        response = request("/api/chat", payload)
        elapsed = time.perf_counter() - start
        message = response.get("message", {})
        text, calls, scores = score_message(message, row)
        results.append({"id": row["id"], "category": row["category"], "text": text,
                        "tool_calls": calls, "latency_seconds": elapsed, "scores": scores})
    report = {"model": args.model, "suite": args.suite, "manifest_digest": matching[0].get("digest"),
              "capabilities": show.get("capabilities", []), "synthetic": True, "results": results}
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(f"Saved {len(results)} synthetic local inference probes to {args.output}")


if __name__ == "__main__":
    main()
