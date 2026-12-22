import json
import unittest

from .ollama_probe import score_message
from .quality_gate import DATA


class OllamaProbeTests(unittest.TestCase):
    def test_transport_metadata_does_not_invalidate_real_tool_call(self):
        rows = [json.loads(line) for line in (DATA / "grounded_v2/test.jsonl").read_text(encoding="utf-8").splitlines()]
        row = next(r for r in rows if r["category"] == "tool")
        call = row["tool_call"]
        message = {"content": "", "tool_calls": [{"id": "synthetic", "function": {"index": 0, **call}}]}
        _, _, scores = score_message(message, row)
        self.assertTrue(scores["native_tool_call_pass"])
        _, _, scores = score_message({"content": "<tool_call>" + json.dumps(call) + "</tool_call>"}, row)
        self.assertFalse(scores["native_tool_call_pass"])


if __name__ == "__main__":
    unittest.main()
