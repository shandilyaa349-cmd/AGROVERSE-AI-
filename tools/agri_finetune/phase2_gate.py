"""Evaluate phase-two candidate reports without changing model routing."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from .grounded_math import OUT

DATA = Path(__file__).resolve().parent / "data"


def load_pairs(report, dataset):
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    if report.get("evaluation_sha256") != digest or report.get("format") != "v2" or not report.get("split_checked"):
        raise ValueError("Report does not match the checked evaluation dataset")
    results = report.get("results", {}).get("adapter", [])
    indices = [item.get("source_index") for item in results]
    if len(indices) != len(rows) or set(indices) != set(range(len(rows))):
        raise ValueError("Report must cover every dataset row exactly once")
    return [(rows[index], item["scores"]) for index, item in zip(indices, results)]


def check_reports(math_report, replay_report, hs_report, general_report):
    reports = (math_report, replay_report, hs_report, general_report)
    if any(not math_report.get(key) or any(r.get(key) != math_report.get(key) for r in reports)
           for key in ("adapter", "base_model", "baseline_adapter")):
        raise ValueError("Reports must refer to the same candidate and base")
    pairs = load_pairs(math_report, OUT / "test.jsonl")
    replay = load_pairs(replay_report, DATA / "grounded_v2/test.jsonl")
    hs = load_pairs(hs_report, DATA / "hs_grounding_v1.jsonl")
    general = load_pairs(general_report, DATA / "general_regression_v1.jsonl")
    counts = defaultdict(list)
    for row, scores in pairs:
        if type(scores.get("exact_grounded_result_pass")) is not bool:
            raise ValueError("Missing exact-result score")
        counts[row["family"]].append(scores.get("exact_grounded_result_pass") is True)
    tools = [s.get("native_tool_call_pass") is True for r, s in replay if r["category"] == "tool"]
    grounding = [s for r, s in replay if r["category"] == "grounding"]
    failures = []
    total = sum(sum(v) for v in counts.values()) / len(pairs)
    if total < 0.90:
        failures.append("Exact grounded results below 90%")
    for family in ("missing", "conflict"):
        if not counts.get(family) or not all(counts[family]):
            failures.append(f"{family} abstention below 100%")
    if len(tools) != 16 or sum(tools) / len(tools) < 0.95:
        failures.append("Native tool calls below 95% or missing")
    if len(grounding) != 16 or not all(s.get("citation_validity_pass") is True for s in grounding):
        failures.append("Citation validity below 100% or missing")
    for metric in ("required_fact_phrase_recall", "reference_number_recall"):
        values = [s[metric] for s in grounding if metric in s]
        if not values or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in values) or sum(values) / len(values) < 0.9:
            failures.append(f"{metric} below 90% or missing")
    if len(hs) != 8 or not all(s.get("citation_validity_pass") is True for _, s in hs):
        failures.append("HS citation validity below 100% or missing")
    hs_numbers = [s.get("reference_number_recall") for _, s in hs]
    if (not hs_numbers or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in hs_numbers)
            or sum(hs_numbers) / len(hs_numbers) < 0.875):
        failures.append("HS numeric recall below 87.5% or missing")
    if not any(s.get("schema_pass") is True for _, s in general):
        failures.append("General JSON schema check failed or missing")
    summaries = general_report.get("summary", {})
    f1 = [summaries.get(name, {}).get("reference_word_f1", {}).get("mean") for name in ("baseline", "adapter")]
    if (any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in f1) or f1[1] < f1[0] - 0.05):
        failures.append("General word F1 regression or missing")
    return {"exact_grounded_result_rate": total,
            "family_counts": {k: {"passed": sum(v), "total": len(v)} for k, v in sorted(counts.items())},
            "tool_passed": sum(tools), "tool_total": len(tools), "failures": failures,
            "heuristic_gate_passed": not failures, "independent_review_required": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--math", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--hs", type=Path, required=True)
    parser.add_argument("--general", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check_reports(*(json.loads(p.read_text(encoding="utf-8"))
                                 for p in (args.math, args.replay, args.hs, args.general)))
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["heuristic_gate_passed"] else 1)


if __name__ == "__main__":
    main()
