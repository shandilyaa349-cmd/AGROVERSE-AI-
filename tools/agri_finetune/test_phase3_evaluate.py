"""Offline tests for Phase 3 evaluation. Run with python -B -m unittest."""

import contextlib
import copy
import io
import unittest
from unittest.mock import Mock, patch

from . import phase3_evaluate as ev


class Phase3EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = ev.evaluate()
        cls.rows = ev.data.build()["validation"]

    def predictions(self):
        return {"candidate": "synthetic-gold-fixture", "split": "validation",
                "dataset_sha256": self.report["dataset_sha256"], "results": [
                    {"id": r["id"], "tool_call": copy.deepcopy(r["tool_call"])} if r["skill"] == "tool"
                    else {"id": r["id"], "answer": r["answer"]} for r in self.rows]}

    def score(self, predictions):
        return ev.score_predictions(predictions, "validation", self.rows, self.report["dataset_sha256"])

    def test_report_distinguishes_contracts_and_readiness(self):
        report = self.report
        self.assertTrue(report["deterministic"]["passed"])
        self.assertEqual(report["deterministic"]["row_checks"]["total"], 48)
        self.assertEqual(report["deterministic"]["contracts"]["isolation"]["passed"], 2)
        self.assertEqual(report["deterministic"]["contracts"]["security"]["total"], 7)
        self.assertEqual(report["model"]["status"], "unmeasured")
        self.assertFalse(report["ready"])
        self.assertEqual(set(report["critical_runtime_gates"].values()), {"unmeasured"})
        self.assertEqual(ev.metric(0, 0)["rate"], None)

    def test_numeric_target_tampering_fails(self):
        for skill in ("percent", "value", "mass", "tool", "missing", "conflict"):
            row = copy.deepcopy(next(r for r in self.rows if r["skill"] == skill))
            row["answer"] = "incorrect"
            with self.subTest(skill=skill), self.assertRaises(ValueError):
                ev.check_row(row)

    def test_required_probes_cannot_be_omitted_or_coerced(self):
        probes = ev.contract_probes()
        del probes["security"]["allowlist_blocks"]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            ev.probe_metrics(probes)
        probes = ev.contract_probes()
        probes["isolation"]["family_rejected"] = 1
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            ev.probe_metrics(probes)
        probes = ev.contract_probes()
        probes["security"]["allowlist_blocks"] = False
        with patch.object(ev, "contract_probes", return_value=probes):
            self.assertFalse(ev.evaluate()["deterministic"]["passed"])

    def test_predictions_are_exact_and_grouped(self):
        predictions = self.predictions()
        summary = ev.summarize(self.score(predictions))
        self.assertEqual(summary["overall"], ev.metric(48, 48))
        self.assertEqual(summary["languages"]["hi"], ev.metric(16, 16))
        self.assertEqual(summary["skills"]["tool"], ev.metric(6, 6))
        i = next(i for i, r in enumerate(self.rows) if r["skill"] == "tool")
        predictions["results"][i]["tool_call"]["name"] = "search_suppliers"
        self.assertEqual(ev.summarize(self.score(predictions))["overall"], ev.metric(47, 48))

    def test_invalid_predictions_fail_closed(self):
        for mutate in (
            lambda p: p.update(dataset_sha256="wrong"),
            lambda p: p.update(split="test"),
            lambda p: p.update(candidate=""),
            lambda p: p["results"].pop(),
            lambda p: p["results"].__setitem__(0, p["results"][1]),
            lambda p: p["results"][0].update(id="unknown"),
            lambda p: p["results"][0].update(extra=True),
        ):
            predictions = self.predictions()
            mutate(predictions)
            with self.assertRaises(ValueError):
                self.score(predictions)

    def test_prediction_json_rejects_ambiguous_or_nonfinite_data(self):
        for text in ('{"candidate":"a","candidate":"b"}', '{"value":NaN}', '{"value":1e999}'):
            path = Mock()
            path.read_text.return_value = text
            with self.assertRaises(ValueError):
                ev.load_predictions(path)

    def test_supplied_perfect_answers_do_not_establish_readiness(self):
        report = ev.evaluate(predictions=self.predictions())
        self.assertEqual(report["model"]["status"], "supplied_unverified")
        self.assertTrue(report["model"]["heuristic_quality_pass"])
        self.assertFalse(report["ready"])

    def test_release_failure_and_cli_exit_status(self):
        with patch.object(ev.data, "check", side_effect=ValueError("Manifest mismatch")):
            with self.assertRaisesRegex(ValueError, "Manifest"):
                ev.evaluate()
            with patch("sys.argv", ["evaluate", "--validation-only"]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ev.main(), 1)
        with patch.object(ev, "evaluate", return_value=self.report), contextlib.redirect_stdout(io.StringIO()):
            with patch("sys.argv", ["evaluate"]):
                self.assertEqual(ev.main(), 1)
            with patch("sys.argv", ["evaluate", "--validation-only"]):
                self.assertEqual(ev.main(), 0)


if __name__ == "__main__":
    unittest.main()
