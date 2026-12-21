"""Evaluate synthetic candidates without making provider requests."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from app.services.ai_evaluation import FIXTURES, assess, fixture_context


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, help="JSON mapping fixture IDs to answer strings")
    parser.add_argument("--model-version", default="synthetic reference answers")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    candidates = json.loads(args.candidates.read_text(encoding="utf-8")) if args.candidates else {
        key: evidence + " [1]" for key, (_, evidence) in FIXTURES.items()
    }
    results = {}
    for key in FIXTURES:
        _, _, sources = fixture_context(key)
        results[key] = assess(str(candidates.get(key, "")), sources, key, structured=key == "rfq" and bool(args.candidates))
    report = {"synthetic": True, "model_version": args.model_version,
              "evaluated_at": datetime.now(timezone.utc).isoformat(), "cases": results,
              "limitations": "Lexical checks are heuristics. Tool permissions and latency require separate runtime tests."}
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
