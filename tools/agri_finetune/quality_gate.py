"""Check local evaluation reports before requesting independent model review.

Passing these heuristic checks never authorizes deployment or changes ASK.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
DATASETS = {
    "grounded": (DATA / "grounded_v2/test.jsonl", 32),
    "general": (DATA / "general_regression_v1.jsonl", 10),
    "hs": (DATA / "hs_grounding_v1.jsonl", 8),
}


def check_reports(reports):
    failures = []
    identity = None
    training_hash = hashlib.sha256((DATA / "grounded_v2/train.jsonl").read_bytes()).hexdigest()
    for name, (dataset, size) in DATASETS.items():
        report = reports[name]
        current = (report.get("base_model"), report.get("adapter"))
        if not all(current) or (identity is not None and current != identity):
            failures.append(f"{name}: model identity mismatch")
        identity = current
        if (report.get("format") != "v2" or report.get("examples") != size
                or report.get("dataset_size") != size or not report.get("split_checked")
                or report.get("training_sha256") != training_hash
                or report.get("evaluation_sha256") != hashlib.sha256(dataset.read_bytes()).hexdigest()):
            failures.append(f"{name}: dataset or format mismatch")

    def threshold(name, metric, minimum, count):
        value = reports[name].get("summary", {}).get("adapter", {}).get(metric, {})
        mean = value.get("mean")
        if (value.get("count", 0) < count or not isinstance(mean, (int, float))
                or not math.isfinite(mean) or mean < minimum):
            failures.append(f"{name}: {metric} below gate or insufficient observations")

    threshold("grounded", "citation_validity_pass", 1.0, 16)
    threshold("grounded", "required_citation_recall", 1.0, 16)
    threshold("grounded", "required_fact_phrase_recall", 0.9, 16)
    threshold("grounded", "reference_number_recall", 0.9, 1)
    threshold("grounded", "native_tool_call_pass", 0.95, 16)
    threshold("grounded", "native_no_call_pass", 1.0, 16)
    threshold("hs", "reference_number_recall", 0.875, 8)
    threshold("hs", "citation_validity_pass", 1.0, 8)
    general = reports["general"].get("summary", {})
    baseline = general.get("baseline", {}).get("reference_word_f1", {}).get("mean")
    adapter = general.get("adapter", {}).get("reference_word_f1", {}).get("mean")
    if (not isinstance(baseline, (int, float)) or not isinstance(adapter, (int, float))
            or not math.isfinite(baseline) or not math.isfinite(adapter) or adapter < baseline - 0.05):
        failures.append("general: word F1 regression or missing score")
    threshold("general", "schema_pass", 1.0, 1)
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in DATASETS:
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    try:
        reports = {name: json.loads(getattr(args, name).read_text(encoding="utf-8")) for name in DATASETS}
        failures = check_reports(reports)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"heuristic_gate_passed": not failures, "failures": failures,
                      "independent_review_required": True}, indent=2))
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
