"""Offline regression checks for v2 grounding and native tool metadata."""
import copy
import json
import unittest

from .dataset_v2 import (
    ROOT,
    TOOLS,
    read_release,
    to_messages,
    validate_call,
    validate_release,
)
from .eval_metrics import read_eval, tool_matches
from .generate_dataset_v2 import build


class GroundedV2Tests(unittest.TestCase):
    def test_release_matches_generator(self):
        rows = read_release()
        self.assertEqual(rows, build())
        counts = validate_release(rows)
        self.assertEqual(counts["train"], {"grounding": 112, "tool": 48})
        for split in ("validation", "test"):
            self.assertEqual(counts[split], {"grounding": 16, "tool": 16})
        for split in rows:
            self.assertEqual(len(read_eval(ROOT / f"{split}.jsonl")), len(rows[split]))

    def test_native_messages_and_legacy_targets(self):
        for rows in read_release().values():
            for row in rows:
                payload = to_messages(row)
                user, assistant = payload["messages"]
                self.assertEqual(user["role"], "user")
                self.assertEqual(assistant["role"], "assistant")
                for note in row["evidence"]:
                    self.assertIn(note, user["content"])
                if row["tool_call"]:
                    self.assertEqual(payload["tools"], TOOLS)
                    self.assertEqual(assistant["tool_calls"][0]["function"], row["tool_call"])
                    self.assertTrue(tool_matches(json.loads(row["answer"]), row["expected_tool"]))
                else:
                    self.assertNotIn("tool_calls", assistant)
                    self.assertEqual(assistant["content"], row["answer"])

    def test_invalid_calls_rejected(self):
        call = {"name": "get_trade_observation", "arguments": {
            "commodity": "rice", "origin": "India", "destination": "UAE", "year": 2024}}
        validate_call(call, TOOLS)
        for change in ({"year": True}, {"year": "2024"}, {"extra": "x"}):
            bad = copy.deepcopy(call)
            bad["arguments"].update(change)
            with self.assertRaises(ValueError):
                validate_call(bad, TOOLS)
        with self.assertRaises(ValueError):
            validate_call({"name": "unknown", "arguments": {}}, TOOLS)

    def test_split_and_citation_leakage_rejected(self):
        rows = read_release()
        rows["test"][0]["family"] = rows["train"][0]["family"]
        with self.assertRaisesRegex(ValueError, "family"):
            validate_release(rows)
        rows = read_release()
        rows["train"][0]["answer"] += " [S9]"
        with self.assertRaisesRegex(ValueError, "cited"):
            validate_release(rows)


if __name__ == "__main__":
    unittest.main()
