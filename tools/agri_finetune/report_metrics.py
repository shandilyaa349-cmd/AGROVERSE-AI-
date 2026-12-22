"""Summarize paired local evaluation results by dataset language and category."""
import argparse
import hashlib
import json
from pathlib import Path

from .eval_metrics import read_eval, summarize


def grouped_report(report: dict, rows: list[dict], dataset_hash: str) -> dict:
    if report.get("evaluation_sha256") != dataset_hash:
        raise ValueError("Evaluation dataset hash does not match the report.")
    result = {}
    for model in ("baseline", "adapter"):
        items = report["results"][model]
        indices = [item["source_index"] for item in items]
        if len(indices) != len(set(indices)) or any(type(i) is not int or not 0 <= i < len(rows) for i in indices):
            raise ValueError("Invalid or repeated source indices.")
        groups = {}
        for item, index in zip(items, indices):
            row = rows[index]
            for field in ("language", "family", "category"):
                if row.get(field):
                    groups.setdefault(field, {}).setdefault(row[field], []).append(item)
        result[model] = {
            field: {name: {"examples": len(group), "scores": summarize(group),
                           "mean_latency_seconds": sum(x["latency_seconds"] for x in group) / len(group)}
                    for name, group in sorted(values.items())}
            for field, values in groups.items()
        }
    if [x["source_index"] for x in report["results"]["baseline"]] != [
        x["source_index"] for x in report["results"]["adapter"]
    ]:
        raise ValueError("Baseline and adapter examples are not paired.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        digest = hashlib.sha256(args.dataset.read_bytes()).hexdigest()
        report = json.loads(args.report.read_text(encoding="utf-8"))
        result = grouped_report(report, read_eval(args.dataset), digest)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)
            out.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
