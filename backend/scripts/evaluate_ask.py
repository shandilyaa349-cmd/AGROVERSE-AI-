"""Run deterministic synthetic evidence and retrieval checks without network access."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from app.services.ask_documents import rank_document_chunks, rank_document_chunks_hybrid
from app.services.ask_quality import VERSION, evaluate_answer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluations" / "ask_synthetic.json"


def run(answers=None):
    dataset = json.loads(DATA.read_text(encoding="utf-8"))
    results = []
    for case in dataset["cases"]:
        rows = [SimpleNamespace(document_id=UUID(int=i + 1), document=SimpleNamespace(original_filename="synthetic.txt"),
                                page_number=1, location=f"page {i + 1}", chunk_index=i, content=p,
                                embedding=[1.0, 0.0] if i == case["relevant"] else [0.0, 1.0])
                for i, p in enumerate(case["passages"])]
        lexical = rank_document_chunks(rows, query=case["question"], limit=len(rows))
        semantic = rank_document_chunks_hybrid(rows, query=case["question"], query_embedding=[1.0, 0.0], limit=len(rows))
        target = UUID(int=case["relevant"] + 1)
        candidate = (answers or {}).get(case["id"], {}) if answers is not None else {
            "answer": case["answer"], "sources": [{"citation_numbers": [1], "excerpt": case["evidence"]}]}
        answer = str(candidate.get("answer", ""))
        quality = evaluate_answer(answer, candidate.get("sources", []))
        results.append({"id": case["id"], "expected_answer_present": case["expected"].lower() in answer.lower(),
                        "lexical_rank": next((i for i, r in enumerate(lexical, 1) if r.document_id == target), None),
                        "hybrid_rank": next((i for i, r in enumerate(semantic, 1) if r.document_id == target), None),
                        "citation_check": quality})
    n = len(results)
    return {"dataset": dataset["version"], "synthetic": True, "model": "none; synthetic vectors",
            "configuration": VERSION, "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "answer_source": "provided candidates" if answers is not None else "reference answers",
            "cases": results, "metrics": {
                "cases": n, "expected_answer_pass": sum(r["expected_answer_present"] for r in results),
                "lexical_precision_at_1": sum(r["lexical_rank"] == 1 for r in results) / n,
                "hybrid_precision_at_1": sum(r["hybrid_rank"] == 1 for r in results) / n,
                "lexical_mrr": sum(1 / r["lexical_rank"] if r["lexical_rank"] else 0 for r in results) / n,
                "citation_checks_pass": sum(not r["citation_check"]["review_required"] for r in results),
            }}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--answers", type=Path, help="Optional local JSON mapping case IDs to answer and sources")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--model-version", help="Model version used to produce supplied candidates")
    parser.add_argument("--config-version", help="Configuration version used to produce supplied candidates")
    args = parser.parse_args()
    report = run(json.loads(args.answers.read_text(encoding="utf-8")) if args.answers else None)
    if args.model_version:
        report["model"] = args.model_version
    if args.config_version:
        report["configuration"] = args.config_version
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))["metrics"]
        report["regressions"] = [k for k, v in report["metrics"].items() if v < baseline.get(k, v)]
    rendered = json.dumps(report, indent=2)
    if args.format == "markdown":
        rendered = "# ASK synthetic evaluation\n\n" + "\n".join(
            f"- {key}: {value}" for key, value in report["metrics"].items())
        rendered += "\n\nReference-answer checks and synthetic vectors are not live model accuracy.\n"
        if report.get("regressions"):
            rendered += "\nRegressions: " + ", ".join(report["regressions"]) + "\n"
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return int(bool(report.get("regressions")))


if __name__ == "__main__":
    raise SystemExit(main())
