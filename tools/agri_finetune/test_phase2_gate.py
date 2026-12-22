import hashlib
import json
import unittest

from .grounded_math import OUT
from .phase2_gate import DATA, check_reports


def report(path, score):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {"adapter": "candidate", "baseline_adapter": "previous", "base_model": "base", "format": "v2", "split_checked": True,
            "evaluation_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "summary": {name: {"reference_word_f1": {"mean": 1.0}} for name in ("baseline", "adapter")},
            "results": {"adapter": [{"source_index": i, "scores": score} for i in range(len(rows))]}}


class Phase2GateTests(unittest.TestCase):
    def test_rejects_missing_scores_and_wrong_dataset(self):
        math = report(OUT / "test.jsonl", {"exact_grounded_result_pass": True})
        replay = report(DATA / "grounded_v2/test.jsonl", {"native_tool_call_pass": True,
                        "citation_validity_pass": True, "required_fact_phrase_recall": 1.0,
                        "reference_number_recall": 1.0})
        hs = report(DATA / "hs_grounding_v1.jsonl", {"citation_validity_pass": True, "reference_number_recall": 1.0})
        general = report(DATA / "general_regression_v1.jsonl", {"schema_pass": True})
        self.assertTrue(check_reports(math, replay, hs, general)["heuristic_gate_passed"])
        math["results"]["adapter"][0]["scores"] = {"exact_grounded_result_pass": False}
        for item in math["results"]["adapter"][1:]:
            item["scores"] = {"exact_grounded_result_pass": False}
        self.assertFalse(check_reports(math, replay, hs, general)["heuristic_gate_passed"])
        math["results"]["adapter"][0]["scores"] = {}
        with self.assertRaises(ValueError):
            check_reports(math, replay, hs, general)
        math["results"]["adapter"][0]["scores"] = {"exact_grounded_result_pass": True}
        replay["evaluation_sha256"] = "wrong"
        with self.assertRaises(ValueError):
            check_reports(math, replay, hs, general)


if __name__ == "__main__":
    unittest.main()
