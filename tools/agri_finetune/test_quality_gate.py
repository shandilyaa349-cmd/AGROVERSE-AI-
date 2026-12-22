import hashlib
import unittest

from .quality_gate import DATA, DATASETS, check_reports


class QualityGateTests(unittest.TestCase):
    def reports(self):
        train = hashlib.sha256((DATA / "grounded_v2/train.jsonl").read_bytes()).hexdigest()
        reports = {}
        for name, (path, size) in DATASETS.items():
            metrics = {
                key: {"mean": 1.0, "count": 100}
                for key in ("citation_validity_pass", "required_citation_recall", "required_fact_phrase_recall",
                            "reference_number_recall", "native_tool_call_pass", "native_no_call_pass",
                            "reference_word_f1", "schema_pass")
            }
            reports[name] = {
                "base_model": "base", "adapter": "adapter", "format": "v2", "examples": size,
                "dataset_size": size, "split_checked": True, "training_sha256": train,
                "evaluation_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "summary": {"adapter": metrics, "baseline": {"reference_word_f1": {"mean": 1.0}}},
            }
        return reports

    def test_pass_requires_all_metrics_and_matching_data(self):
        reports = self.reports()
        self.assertEqual(check_reports(reports), [])
        reports["grounded"]["summary"]["adapter"]["citation_validity_pass"]["mean"] = float("nan")
        reports["hs"]["evaluation_sha256"] = "wrong"
        self.assertEqual(len(check_reports(reports)), 2)

    def test_missing_metrics_and_mismatched_models_fail(self):
        reports = self.reports()
        reports["general"]["adapter"] = "other"
        del reports["grounded"]["summary"]["adapter"]["native_tool_call_pass"]
        self.assertGreaterEqual(len(check_reports(reports)), 2)


if __name__ == "__main__":
    unittest.main()
