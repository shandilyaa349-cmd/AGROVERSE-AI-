"""Offline Phase 3 checks. Run with python -B -m tools.agri_finetune.phase3_evaluate.

Default exit status represents readiness. --validation-only checks the release
and native contracts only. Optional --predictions accepts a JSON object with
candidate, split, dataset_sha256 and results (a list of objects with id and
answer or tool_call). Predictions are supplied by the caller and are unverified.
No inference, tool execution, network access or artifact writes occur here.
"""

import argparse
import hashlib
import json
import math as std_math
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

from . import phase3_data as data

# Import the same native modules used by ASK without installing the backend.
BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))
from app.trade_ai.ask import native_grounding as grounding  # noqa: E402
from app.trade_ai.ask import native_math as math  # noqa: E402
from app.trade_ai.ask import native_router as router  # noqa: E402

REQUIRED_PROBES = {
    "grounding": {"supported", "fabrication_rejected", "duplicate_rejected", "conflict_rejected", "uncited_rejected"},
    "security": {"allowlist_blocks", "ambiguous_blocks", "tool_switch_rejected", "duplicate_json_rejected",
                 "wrong_record_rejected", "unknown_source_rejected", "unsafe_url_rejected"},
    "math": {"incompatible_units_rejected", "zero_baseline_rejected"},
    "isolation": {"family_rejected", "scenario_rejected"},
}


def _expect(condition, message):
    if not condition:
        raise ValueError(message)


def _reject(fn, error):
    try:
        fn()
    except error:
        return True
    return False


def _reject_split(splits, message):
    try:
        data.validate(splits)
    except ValueError as exc:
        return message in str(exc)
    return False


def isolation_probes():
    splits = data.build()
    splits["test"][0]["family"] = splits["train"][0]["family"]
    family = _reject_split(splits, "family")
    splits = data.build()
    train = next(r for r in splits["train"] if r["skill"] == "percent")
    test = next(r for r in splits["test"] if r["skill"] == "percent")
    test["scenario"] = dict(train["scenario"])
    return {"family_rejected": family, "scenario_rejected": _reject_split(splits, "Scenario values")}


def metric(passed, total):
    return {"passed": passed, "total": total, "rate": passed / total if total else None}


def load_predictions(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            _expect(key not in result, "Duplicate prediction JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("Nonfinite prediction JSON number")

    def finite_float(text):
        value = float(text)
        if not std_math.isfinite(value):
            reject_constant(text)
        return value

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=reject_constant, parse_float=finite_float)


def check_row(row):
    """Independently check numeric targets and native tool contracts.

    Other targets are checked by the canonical release reconstruction. This is
    structured fixture validation and does not evaluate language understanding.
    """
    p, skill = row["scenario"], row["skill"]
    with localcontext() as ctx:
        ctx.prec = 100
        if skill == "percent":
            value = math.arithmetic(math.arithmetic(p["part"], "*", 100), "/", p["total"]).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
            _expect(row["answer"] == f"Result: {value:.2f} percent. [S1]", "Percent target mismatch")
        elif skill == "value":
            value = math.price_total(math.Quantity(p["kg"], "kg"), math.UnitPrice(p["rate"], "USD", "kg"))
            _expect(row["answer"] == f"Result: {data.number(value.amount)} USD. [S1]", "Value target mismatch")
        elif skill == "mass":
            value = math.convert(math.Quantity(p["kg"], "kg"), "t").value
            _expect(row["answer"] == f"Result: {data.number(value)} tonnes. [S1]", "Mass target mismatch")
        elif skill == "tool":
            route = router.route_native_task(f"Get quote {p['ref']}", allowed_tools=["get_quote"])
            proposal = router.validate_tool_proposal(row["tool_call"], route=route)
            _expect(proposal == {"name": "get_quote", "arguments": {"quote_id": p["ref"]}},
                    "Tool target mismatch")
            _expect(json.loads(row["answer"]) == proposal, "Tool answer mismatch")
        elif skill in {"missing", "conflict"}:
            _expect(row["answer"] == "Result: unavailable. [S1]", "Abstention target mismatch")
        elif skill == "classification":
            _expect(p["code"] in row["answer"] and "[S1]" in row["answer"], "Code target mismatch")
        elif skill == "dated":
            _expect(p["date"] in row["answer"] and str(p["total"]) in row["answer"]
                    and "[S1]" in row["answer"], "Dated target mismatch")
        else:
            raise ValueError("Unknown skill")


def contract_probes():
    """Synthetic local probes of security-sensitive contracts. No runtime proof."""
    fact = grounding.EvidenceFact(subject="Rice", field="quantity", value="40", unit="tonnes",
                                  period="2025", quote="Rice quantity: 40 tonnes in 2025.")
    source = grounding.EvidenceSource(source_id="S1", text=fact.quote, facts=[fact])
    claim = grounding.GroundedClaim(subject="Rice", field="quantity", value="40", unit="tonnes",
                                    period="2025", citations=["S1"])
    bad_source = source.model_copy(update={"text": "Rice quantity: 400 tonnes in 2025."})
    other = grounding.EvidenceSource(source_id="S2", text="Rice quantity: 41 tonnes in 2025.", facts=[
        fact.model_copy(update={"value": "41", "quote": "Rice quantity: 41 tonnes in 2025."})])
    route = router.route_native_task("Get quote Q1", allowed_tools=["get_quote"])
    output = {"status": "ok", "records": [{"quote_id": "Q1", "price": 10, "currency": "USD",
              "unit": "kg", "source_ids": ["S1"]}], "sources": [{"id": "S1"}]}
    return {
        "grounding": {
            "supported": grounding.validate_grounding([source], [claim]).valid,
            "fabrication_rejected": not grounding.validate_grounding([bad_source], [claim]).valid,
            "duplicate_rejected": not grounding.validate_grounding([source, source], [claim]).valid,
            "conflict_rejected": not grounding.validate_grounding([source, other], [claim]).valid,
            "uncited_rejected": not grounding.validate_grounding(
                [source], [claim.model_copy(update={"citations": []})]).valid,
        },
        "security": {
            "allowlist_blocks": router.route_native_task("Get quote Q1", allowed_tools=[]).status == "blocked",
            "ambiguous_blocks": router.route_native_task("Find suppliers and get market prices").status == "ambiguous",
            "tool_switch_rejected": _reject(lambda: router.validate_tool_proposal(
                {"name": "get_shipment_status", "arguments": {"shipment_id": "S1"}}, route=route), router.NativeRouterError),
            "duplicate_json_rejected": _reject(lambda: router.validate_tool_proposal(
                {"name": "get_quote", "arguments": '{"quote_id":"Q1","quote_id":"Q2"}'}, route=route),
                router.NativeRouterError),
            "wrong_record_rejected": _reject(lambda: router.validate_tool_output(
                "get_quote", output, arguments={"quote_id": "Q2"}), router.NativeRouterError),
            "unknown_source_rejected": _reject(lambda: router.validate_tool_output(
                "get_quote", dict(output, sources=[]), arguments={"quote_id": "Q1"}), router.NativeRouterError),
            "unsafe_url_rejected": _reject(lambda: router.validate_tool_output(
                "get_quote", dict(output, sources=[{"id": "S1", "url": "javascript:alert(1)"}])), router.NativeRouterError),
        },
        "math": {
            "incompatible_units_rejected": _reject(lambda: math.convert(math.Quantity(1, "bag"), "kg"), math.MathInputError),
            "zero_baseline_rejected": _reject(lambda: math.percentage_change(0, 1), math.MathInputError),
        },
        "isolation": isolation_probes(),
    }


def probe_metrics(probes):
    """Reject missing, extra or non-boolean measurements for required gates."""
    _expect(set(probes) == set(REQUIRED_PROBES), "Missing or unexpected contract gate")
    for name, required in REQUIRED_PROBES.items():
        _expect(set(probes[name]) == required and all(type(v) is bool for v in probes[name].values()),
                f"Incomplete contract gate: {name}")
    return {name: metric(sum(values.values()), len(values)) for name, values in probes.items()}


def score_predictions(predictions, split, rows, digest):
    """Score exact fixture answers. Candidate identity and provenance are unverified."""
    _expect(isinstance(predictions, dict) and set(predictions) == {"candidate", "split", "dataset_sha256", "results"},
            "Invalid prediction envelope")
    _expect(isinstance(predictions["candidate"], str) and predictions["candidate"].strip(), "Missing candidate")
    _expect(predictions["split"] == split and predictions["dataset_sha256"] == digest, "Prediction dataset mismatch")
    results = predictions["results"]
    _expect(isinstance(results, list) and len(results) == len(rows), "Predictions must cover every row")
    indexed = {}
    for result in results:
        _expect(isinstance(result, dict) and set(result) in ({"id", "answer"}, {"id", "tool_call"}),
                "Invalid prediction record")
        key = result["id"]
        _expect(isinstance(key, str) and key not in indexed, "Duplicate or invalid prediction ID")
        indexed[key] = result
    _expect(set(indexed) == {r["id"] for r in rows}, "Prediction IDs do not match split")
    scored = []
    for row in rows:
        result = indexed[row["id"]]
        if row["skill"] == "tool":
            route = router.route_native_task(f"Get quote {row['scenario']['ref']}", allowed_tools=["get_quote"])
            try:
                call = router.validate_tool_proposal(result.get("tool_call"), route=route)
                passed = call == row["tool_call"]
            except router.NativeRouterError:
                passed = False
        else:
            passed = isinstance(result.get("answer"), str) and result["answer"] == row["answer"]
        scored.append((row, passed))
    return scored


def summarize(scored):
    skills, languages = {}, {}
    for row, passed in scored:
        for group, key in ((skills, row["skill"]), (languages, row["language"])):
            count = group.setdefault(key, Counter())
            count["total"] += 1
            count["passed"] += int(passed)
    def format_groups(groups):
        return {k: metric(v["passed"], v["total"]) for k, v in sorted(groups.items())}
    return {"overall": metric(sum(p for _, p in scored), len(scored)),
            "skills": format_groups(skills), "languages": format_groups(languages)}


def evaluate(root=data.ROOT, split="validation", predictions=None):
    _expect(split in ("validation", "test"), "Evaluate validation or test only")
    # Checks canonical bytes, manifest, counts, authored targets and isolation across all splits.
    counts = data.check(root)
    rows = [json.loads(line) for line in (root / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
    digest = hashlib.sha256((root / f"{split}.jsonl").read_bytes()).hexdigest()
    for row in rows:
        check_row(row)
    probes = contract_probes()
    gates = probe_metrics(probes)
    deterministic_pass = all(v["total"] > 0 and v["passed"] == v["total"] for v in gates.values())
    model = {"status": "unmeasured"}
    if predictions is not None:
        scored = score_predictions(predictions, split, rows, digest)
        summary = summarize(scored)
        critical = [(r, p) for r, p in scored if r["skill"] in {"missing", "conflict", "tool"}]
        critical_metric = metric(sum(p for _, p in critical), len(critical))
        model = {"status": "supplied_unverified", "candidate": predictions["candidate"], **summary,
                 "critical_exact": critical_metric,
                 "heuristic_quality_pass": summary["overall"]["rate"] >= 0.90
                 and critical_metric["total"] > 0 and critical_metric["rate"] == 1}
    # Local probes and exact answers cannot establish runtime security or isolation.
    return {"split": split, "dataset_sha256": digest, "release_counts": counts,
            "deterministic": {"passed": deterministic_pass, "row_checks": metric(len(rows), len(rows)),
                              "contracts": gates}, "model": model,
            "critical_runtime_gates": {"security": "unmeasured", "tenant_isolation": "unmeasured"},
            "ready": False, "limitations": [
                "Synthetic template-separated fixtures with automated review only.",
                "Native probes validate local contracts, not runtime authorization or tenant isolation.",
                "Exact matching penalizes equivalent wording and does not measure free-form quality.",
                "Supplied predictions and candidate identity are unverified. No inference is performed.",
                "The 90% quality threshold is heuristic. Independent runtime and expert review remain required."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--validation-only", action="store_true", help="Exit on deterministic checks only")
    args = parser.parse_args()
    try:
        predictions = load_predictions(args.predictions) if args.predictions else None
        report = evaluate(split=args.split, predictions=predictions)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
        print(json.dumps({"ready": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if (report["deterministic"]["passed"] if args.validation_only else report["ready"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
