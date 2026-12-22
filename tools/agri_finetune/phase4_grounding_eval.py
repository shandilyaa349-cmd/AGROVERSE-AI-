"""Offline structured grounding evaluation on a fixed synthetic holdout.

This evaluates retrieval and rendering contracts. It performs no model inference
and provides no independent expert review or evidence of source authenticity.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.trade_ai.ask.native_grounding import (
    EvidenceQuery,
    EvidenceSource,
    answer_from_evidence,
    derive_from_evidence,
    grounded_prompt,
)

HOLDOUT = Path(__file__).parent / "data" / "phase4_grounding_holdout.jsonl"
DERIVED_HOLDOUT = Path(__file__).parent / "data" / "phase4_derived_holdout.jsonl"


def evaluate_derived(path=DERIVED_HOLDOUT):
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Empty holdout or duplicate case ID")
    failures = []
    for row in rows:
        result = derive_from_evidence(row["operation"], EvidenceQuery.model_validate(row["total"]),
                                      EvidenceQuery.model_validate(row["part"]),
                                      [EvidenceSource.model_validate(r) for r in row["records"]])
        expected = row["expected"]
        if (result.status != expected["status"] or result.value != expected["value"]
                or result.unit != expected["unit"]):
            failures.append({"id": row["id"], "actual_status": result.status, "actual_value": result.value})
    return {"dataset_sha256": hashlib.sha256(raw).hexdigest(), "total": len(rows),
            "passed": len(rows) - len(failures), "failures": failures}


def evaluate(path=HOLDOUT):
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Empty holdout or duplicate case ID")
    groups = {}
    failures = []
    for row in rows:
        result = answer_from_evidence(EvidenceQuery.model_validate(row["query"]),
                                      [EvidenceSource.model_validate(r) for r in row["records"]])
        expected = row["expected"]
        status_ok = result.status == expected["status"]
        if expected["status"] == "supported":
            content_ok = (result.claim is not None and result.answer is not None
                          and result.claim.value == expected["value"]
                          and result.claim.citations == expected["citations"]
                          and all(f"[{c}]" in result.answer for c in expected["citations"]))
            prompt_ok = False
            if result.status == "supported" and result.claim:
                data = json.loads(grounded_prompt(result)[1]["content"])
                prompt_ok = (data["value"] == expected["value"]
                             and data["citations"] == expected["citations"])
        else:
            content_ok = result.claim is None and result.answer is None
            prompt_ok = True
        passed = status_ok and content_ok and prompt_ok
        for key in ("overall", row["category"]):
            counts = groups.setdefault(key, Counter())
            counts.update(total=1, passed=int(passed), status=int(status_ok),
                          content=int(content_ok), prompt=int(prompt_ok))
        if not passed:
            failures.append({"id": row["id"], "actual_status": result.status,
                             "status_ok": status_ok, "content_ok": content_ok, "prompt_ok": prompt_ok})
    return {"dataset_sha256": hashlib.sha256(raw).hexdigest(), "metrics": groups,
            "failures": failures, "model_inference": False, "expert_review": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", type=Path, default=HOLDOUT)
    args = parser.parse_args()
    report = evaluate(args.holdout)
    report["derived"] = evaluate_derived()
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(bool(report["failures"] or report["derived"]["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
