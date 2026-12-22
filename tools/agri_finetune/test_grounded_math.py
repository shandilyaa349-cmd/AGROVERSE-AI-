import json
import unittest
from decimal import Decimal

from .grounded_math import FAMILIES, OUT, generate, make_row, score_answer
from .native_tools import score_native


class GroundedMathTests(unittest.TestCase):
    def test_release_and_split_separation(self):
        splits = generate()
        seen = set()
        evidence_seen = set()
        for name, rows in splits.items():
            saved = [json.loads(line) for line in (OUT / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows, saved)
            questions = {row["question"] for row in rows}
            self.assertEqual(len(questions), len(rows))
            self.assertFalse(seen & questions)
            seen.update(questions)
            evidence = {(r["family"], tuple(r["evidence"])) for r in rows if r["category"] == "trade_math"}
            self.assertFalse(evidence_seen & evidence)
            evidence_seen.update(evidence)

    def test_scoring_requires_result_and_citation(self):
        for family in FAMILIES:
            row = make_row(family, "test", 0)
            self.assertTrue(score_answer(row["answer"], row))
            self.assertTrue(score_native(row["answer"], row)["exact_grounded_result_pass"])
            self.assertFalse(score_answer(row["answer"].replace("[S1]", "[S2]"), row))
            if row["expected_value"] is not None:
                wrong = f"Result: {Decimal(row['expected_value']) + 1} {row['expected_unit']}. [S1]"
                self.assertFalse(score_answer(wrong, row))

    def test_incomplete_evidence_abstains(self):
        for family in ("missing", "conflict"):
            row = make_row(family, "test", 1)
            self.assertIsNone(row["expected_value"])
            self.assertFalse(score_answer("Result: 10 tonnes. [S1]", row))


if __name__ == "__main__":
    unittest.main()
