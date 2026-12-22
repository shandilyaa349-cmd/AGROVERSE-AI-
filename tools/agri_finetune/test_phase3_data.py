"""Offline tests for the Phase 3 synthetic release."""

import copy
import unittest
from decimal import ROUND_HALF_UP, Decimal

from . import phase3_data as data
from .native_tools import native_assistant_message, native_messages


class Phase3DataTests(unittest.TestCase):
    def test_release_and_counts(self):
        counts = data.check()
        self.assertEqual([counts[s]["total"] for s in data.SPLITS], [240, 48, 48])
        for split in data.SPLITS:
            self.assertEqual(set(counts[split]["languages"]), set(data.LANGUAGES))

    def test_native_format_and_calculations(self):
        for rows in data.build().values():
            for row in rows:
                prompt = native_messages(row)[0]["content"]
                self.assertNotIn(row["id"], prompt)
                target = native_assistant_message(row)
                if row["skill"] == "tool":
                    self.assertEqual(target["tool_calls"][0]["function"], row["tool_call"])
                else:
                    self.assertIn("[S1]", target["content"])
                    self.assertIn(row["evidence"][0], prompt)
                p = row["scenario"]
                expected = None
                if row["skill"] == "percent":
                    expected = (Decimal(p["part"]) * 100 / Decimal(p["total"])).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP)
                    unit = "percent"
                elif row["skill"] == "value":
                    expected, unit = Decimal(p["kg"]) * Decimal(p["rate"]), "USD"
                elif row["skill"] == "mass":
                    expected, unit = Decimal(p["kg"]) / 1000, "tonnes"
                if expected is not None:
                    result = format(expected, ".2f") if row["skill"] == "percent" else data.number(expected)
                    self.assertEqual(row["answer"], f"Result: {result} {unit}. [S1]")

    def test_cross_split_family_and_duplicate_prompt_rejected(self):
        splits = data.build()
        splits["test"][0]["family"] = splits["train"][0]["family"]
        with self.assertRaisesRegex(ValueError, "family"):
            data.validate(splits)
        splits = data.build()
        splits["train"][1]["question"] = splits["train"][0]["question"]
        splits["train"][1]["evidence"] = splits["train"][0]["evidence"]
        with self.assertRaisesRegex(ValueError, "Duplicate prompt"):
            data.validate(splits)

    def test_private_text_and_target_tampering_rejected(self):
        splits = data.build()
        splits["train"][0]["question"] += " contact@example.com"
        with self.assertRaisesRegex(ValueError, "private"):
            data.validate(splits)
        splits = data.build()
        splits["train"][0]["answer"] += " [S9]"
        with self.assertRaisesRegex(ValueError, "deterministic"):
            data.validate(splits)

    def test_scenario_collision_rejected(self):
        splits = data.build()
        train = next(r for r in splits["train"] if r["skill"] == "percent")
        test = next(r for r in splits["test"] if r["skill"] == "percent")
        test["scenario"] = copy.deepcopy(train["scenario"])
        with self.assertRaisesRegex(ValueError, "Scenario values"):
            data.validate(splits)


if __name__ == "__main__":
    unittest.main()
