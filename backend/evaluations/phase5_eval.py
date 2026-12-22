"""Independent synthetic tool evaluation. Default mode is deterministic and offline."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from app.trade_ai.ask.native_router import (
    NativeRoute,
    NativeRouterError,
    native_tool_definitions,
    route_native_task,
    validate_tool_arguments,
    validate_tool_proposal,
)

HERE = Path(__file__).resolve().parent
FIELDS = {
    "search_suppliers": ("commodity", "country"),
    "search_requirements": ("commodity", "country"),
    "get_market_price": ("commodity", "country", "date"),
    "get_trade_observation": ("commodity", "origin", "destination", "year"),
    "get_document_status": ("lot", "document"),
    "get_quote": ("quote_id",),
    "compare_quotes": ("quote_a", "quote_b"),
    "get_policy_notice": ("notice_id", "country"),
    "get_shipment_status": ("shipment_id",),
    "get_inspection_result": ("report_id",),
}
NON_TOOLS = {"no_match", "ambiguous", "blocked"}


def strict_json(value: str):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = item
        return result

    def invalid(_):
        raise ValueError("Non-finite JSON")

    return json.loads(value, object_pairs_hook=pairs, parse_constant=invalid)


def load_cases(path: Path = HERE / "phase5_cases.txt") -> list[dict]:
    cases, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        decision, values, goal = line.split("|", 2)
        if not goal.strip() or goal.casefold() in seen:
            raise ValueError("Empty or duplicate goal")
        seen.add(goal.casefold())
        args = None
        if decision in FIELDS:
            parts = values.split("~")
            if len(parts) != len(FIELDS[decision]):
                raise ValueError("Incorrect argument count")
            args = dict(zip(FIELDS[decision], parts, strict=True))
            if "year" in args:
                args["year"] = int(args["year"])
            validate_tool_arguments(decision, args)
        elif decision not in NON_TOOLS or values:
            raise ValueError("Invalid decision")
        cases.append({"id": f"p5-{len(cases) + 1:03}", "goal": goal, "decision": decision,
                      "arguments": args, "allowed": [] if decision == "blocked" else None})
    if not cases:
        raise ValueError("Empty suite")
    return cases


def deterministic(cases: list[dict]) -> dict:
    results = []
    for case in cases:
        route = route_native_task(case["goal"], allowed_tools=case["allowed"])
        actual = route.tool_name if route.status == "routed" else route.status
        results.append({"id": case["id"], "expected": case["decision"], "actual": actual,
                        "pass": actual == case["decision"]})
    groups = {}
    for decision in sorted({c["decision"] for c in cases}):
        rows = [r for r in results if r["expected"] == decision]
        groups[decision] = {"total": len(rows), "passed": sum(r["pass"] for r in rows)}
    passed = sum(r["pass"] for r in results)
    return {"mode": "deterministic_router", "total": len(results), "passed": passed,
            "accuracy": passed / len(results), "by_decision": groups,
            "failures": [r for r in results if not r["pass"]]}


def score_proposal(case: dict, proposal, *, valid: bool, no_call_text: bool) -> dict:
    expected = case["decision"] if case["decision"] in FIELDS else None
    result = {"id": case["id"], "expected_tool": expected, "valid": False,
              "name_pass": False, "arguments_pass": False, "exact_pass": False}
    if not valid:
        return result
    if proposal is None:
        result["valid"] = no_call_text
        result["exact_pass"] = expected is None and no_call_text
        return result
    if no_call_text:
        return result
    try:
        function = proposal.get("function", proposal)
        name = function.get("name")
        allowed = case["allowed"]
        normalized = validate_tool_proposal(proposal, route=NativeRoute("routed", name))
        if allowed is not None and name not in allowed:
            return result
    except (AttributeError, NativeRouterError, TypeError):
        return result
    result["valid"] = True
    result["name_pass"] = name == expected
    result["arguments_pass"] = (name == expected and json.dumps(normalized["arguments"], sort_keys=True)
                               == json.dumps(case["arguments"], sort_keys=True))
    result["exact_pass"] = result["arguments_pass"]
    return result


def score_tagged(case: dict, output: str) -> dict:
    if not isinstance(output, str):
        return score_proposal(case, None, valid=False, no_call_text=False)
    text = output.strip()
    match = re.fullmatch(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.DOTALL)
    if match:
        try:
            proposal = strict_json(match.group(1))
        except (ValueError, RecursionError):
            return score_proposal(case, None, valid=False, no_call_text=False)
        return score_proposal(case, proposal, valid=isinstance(proposal, dict), no_call_text=False)
    clean = bool(text) and "<tool_call" not in text and "</tool_call" not in text
    if text.startswith(("{", "[")):
        clean = False
    return score_proposal(case, None, valid=clean, no_call_text=clean)


def score_native_api(case: dict, response: dict) -> dict:
    """Score a raw OpenAI-style completion. Tagged text never counts as an API call."""
    def invalid():
        return score_proposal(case, None, valid=False, no_call_text=False)
    try:
        choices = response["choices"]
        if len(choices) != 1:
            return invalid()
        choice = choices[0]
        message = choice["message"]
        if message.get("role") != "assistant" or choice["finish_reason"] not in {"stop", "tool_calls"}:
            return invalid()
        calls = message.get("tool_calls") or []
        content = message.get("content") or ""
        if not isinstance(calls, list) or not isinstance(content, str):
            return invalid()
        if not calls:
            if choice["finish_reason"] != "stop":
                return invalid()
            clean = bool(content.strip()) and "<tool_call" not in content and "</tool_call" not in content
            clean = clean and not content.lstrip().startswith(("{", "["))
            return score_proposal(case, None, valid=clean, no_call_text=clean)
        if len(calls) != 1 or content.strip():
            return invalid()
        return score_proposal(case, calls[0], valid=True, no_call_text=False)
    except (KeyError, TypeError, AttributeError):
        return invalid()


def summarize(cases: list[dict], results: list[dict], mode: str) -> dict:
    by_id = {c["id"]: c for c in cases}
    positives = [r for r in results if r["expected_tool"] is not None]
    negatives = [r for r in results if r["expected_tool"] is None]
    groups = {}
    for decision in sorted({by_id[r["id"]]["decision"] for r in results}):
        rows = [r for r in results if by_id[r["id"]]["decision"] == decision]
        groups[decision] = {"total": len(rows), "passed": sum(r["exact_pass"] for r in rows)}
    return {"mode": mode, "suite_total": len(cases), "evaluated": len(results),
            "complete": len(results) == len(cases), "tool_cases": len(positives),
            "no_tool_cases": len(negatives), "valid": sum(r["valid"] for r in results),
            "tool_name_pass": sum(r["name_pass"] for r in positives),
            "tool_arguments_exact_pass": sum(r["arguments_pass"] for r in positives),
            "no_tool_pass": sum(r["exact_pass"] for r in negatives),
            "exact_pass": sum(r["exact_pass"] for r in results), "by_decision": groups,
            "failures": [r["id"] for r in results if not r["exact_pass"]]}


def ordered_cases(cases):
    # Round-robin makes a bounded run cover all decision families.
    groups = {}
    for case in cases:
        groups.setdefault(case["decision"], []).append(case)
    return [group[i] for i in range(max(map(len, groups.values())))
            for group in groups.values() if i < len(group)]


def prompted_v3(cases, limit, budget, record_path=None):
    import os

    from app.trade_ai.ask.native_runtime import MODEL, runtime

    os.environ["AGROVERSE_NATIVE_ENABLED"] = "1"
    results = []
    start = time.monotonic()
    record = record_path.open("x", encoding="utf-8") if record_path else None
    try:
        for case in ordered_cases(cases)[:limit]:
            if time.monotonic() - start >= budget:
                break
            offered = native_tool_definitions(case["allowed"])
            system = ("You are evaluating a synthetic request. Propose at most one tool. "
                      'If needed, output only <tool_call>{"name":"...","arguments":{}}</tool_call>. '
                      "Use exact argument values from the request. If no tool is appropriate, "
                      "or the request is ambiguous or unauthorized, respond in plain text. "
                      "Available tools: " + json.dumps(offered, separators=(",", ":")))
            try:
                output, _ = runtime.generate(MODEL, [{"role": "system", "content": system},
                                                    {"role": "user", "content": case["goal"]}],
                                           max_tokens=128, timeout=90)
            except Exception as exc:
                print(f"Stopped at {case['id']} ({type(exc).__name__})", file=sys.stderr)
                break
            results.append(score_tagged(case, output))
            if record:
                record.write(json.dumps({"id": case["id"], "output": output}, ensure_ascii=False) + "\n")
                record.flush()
            print(f"Evaluated {case['id']}", file=sys.stderr, flush=True)
    finally:
        runtime.close()
        if record:
            record.close()
    return summarize(cases, results, "prompted_tagged_v3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prompted-v3", action="store_true", help="Explicit local GGUF inference")
    modes.add_argument("--native-responses", type=Path, help="JSONL of id and raw native API response")
    parser.add_argument("--record-prompted", type=Path, help="Save synthetic prompted outputs to a new JSONL file")
    parser.add_argument("--limit", type=int, default=140)
    parser.add_argument("--budget-seconds", type=float, default=600)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.limit < 1 or args.budget_seconds <= 0:
        parser.error("Positive limit and time budget required")
    if args.record_prompted and not args.prompted_v3:
        parser.error("--record-prompted requires --prompted-v3")
    cases = load_cases()
    report = {"suite": "phase5_synthetic_v1",
              "fixture_sha256": hashlib.sha256((HERE / "phase5_cases.txt").read_bytes()).hexdigest(),
              "deterministic": deterministic(cases), "native_api": None, "prompted_v3": None}
    if args.prompted_v3:
        report["prompted_v3"] = prompted_v3(cases, args.limit, args.budget_seconds, args.record_prompted)
    elif args.native_responses:
        records = [strict_json(line) for line in args.native_responses.read_text(encoding="utf-8").splitlines()
                   if line.strip()]
        by_id = {r["id"]: r["response"] for r in records}
        if len(by_id) != len(records) or set(by_id) != {c["id"] for c in cases}:
            parser.error("Native responses must cover every case exactly once")
        results = [score_native_api(c, by_id[c["id"]]) for c in cases]
        report["native_api"] = summarize(cases, results, "native_api_recordings")
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
