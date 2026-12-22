import unittest

from .report_metrics import grouped_report


class ReportMetricsTests(unittest.TestCase):
    def setUp(self):
        item = {"source_index": 0, "scores": {"reference_word_f1": 0.5}, "latency_seconds": 2}
        self.report = {"evaluation_sha256": "abc", "results": {"baseline": [item], "adapter": [item]}}
        self.rows = [{"language": "hi", "family": "stock"}]

    def test_groups_paired_scores(self):
        result = grouped_report(self.report, self.rows, "abc")
        self.assertEqual(result["adapter"]["language"]["hi"]["examples"], 1)
        self.assertEqual(result["baseline"]["family"]["stock"]["scores"]["reference_word_f1"]["mean"], 0.5)

    def test_rejects_wrong_dataset_and_unpaired_results(self):
        with self.assertRaises(ValueError):
            grouped_report(self.report, self.rows, "wrong")
        self.report["results"]["adapter"] = []
        with self.assertRaises(ValueError):
            grouped_report(self.report, self.rows, "abc")

    def test_rejects_duplicate_indices(self):
        self.report["results"]["baseline"] *= 2
        with self.assertRaises(ValueError):
            grouped_report(self.report, self.rows, "abc")
