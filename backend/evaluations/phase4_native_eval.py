"""Offline routing evaluation. Run from backend with python -m evaluations.phase4_native_eval."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from app.trade_ai.ask.native_router import native_tool_definitions, route_native_task

HERE = Path(__file__).resolve().parent


def evaluate(cases_path: Path = HERE / "phase4_native_cases.tsv") -> dict:
    with cases_path.open(encoding="utf-8", newline="") as stream:
        cases = list(csv.DictReader(stream, delimiter="|"))
    goals = [row["goal"].strip().casefold() for row in cases]
    if not cases or len(set(goals)) != len(goals):
        raise ValueError("Evaluation goals must be nonempty and unique")
    tools = {item["function"]["name"] for item in native_tool_definitions()}
    counts: Counter[str] = Counter()
    correct: Counter[str] = Counter()
    failures = []
    for index, row in enumerate(cases, 1):
        expected = row["expected"]
        if expected not in tools | {"no_match", "ambiguous", "blocked"}:
            raise ValueError("Unknown expected decision")
        allowed = () if expected == "blocked" else None
        route = route_native_task(row["goal"], allowed_tools=allowed)
        actual = route.tool_name if route.status == "routed" else route.status
        counts[expected] += 1
        if actual == expected:
            correct[expected] += 1
        else:
            failures.append({"case": index, "expected": expected, "actual": actual, "goal": row["goal"]})
    total = len(cases)
    passed = sum(correct.values())
    return {
        "suite": "phase4_native_routing_v1",
        "mode": "offline_deterministic",
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "accuracy": round(passed / total, 6),
        "by_expected": {key: {"total": counts[key], "passed": correct[key]} for key in sorted(counts)},
        "failures": failures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    raise SystemExit(1 if report["failed"] else 0)


if __name__ == "__main__":
    main()
