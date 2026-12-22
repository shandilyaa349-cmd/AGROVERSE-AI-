"""Pure unit tests for the v2 contract. No model or network access."""
import unittest

from .eval_metrics import score_output
from .native_tools import (
    native_assistant_message,
    native_metadata,
    native_prompt,
    parse_native_call,
    score_native,
)

TOOLS = [{"type": "function", "function": {"name": "lookup", "description": "Read a synthetic record",
          "parameters": {"type": "object", "properties": {"id": {"type": "string"}}}}}]
CALL = {"name": "lookup", "arguments": {"id": "N1"}}
ROW = {"question": "Synthetic: check the note", "answer": "Reported only [N1].",
       "metadata": {"tools": TOOLS, "tool_call": CALL,
                    "sources": [{"id": "N1", "text": "Reported only"}], "required_source_ids": ["N1"]}}


class NativeToolsTests(unittest.TestCase):
    def test_native_template_and_training_message(self):
        class Tokenizer:
            chat_template = "present"

            def apply_chat_template(self, messages, **kwargs):
                self.messages, self.kwargs = messages, kwargs
                return [1, 2]

        tokenizer = Tokenizer()
        self.assertEqual(native_prompt(tokenizer, ROW), [1, 2])
        self.assertEqual(tokenizer.kwargs["tools"], TOOLS)
        self.assertFalse(tokenizer.kwargs["enable_thinking"])
        self.assertIn("[N1] Reported only", tokenizer.messages[0]["content"])
        self.assertNotIn("lookup", tokenizer.messages[0]["content"])
        self.assertEqual(native_assistant_message(ROW)["tool_calls"][0]["function"], CALL)
        with self.assertRaises(ValueError):
            native_prompt(object(), ROW)

    def test_native_scoring(self):
        text = '<tool_call>\n{"name":"lookup","arguments":{"id":"N1"}}\n</tool_call>'
        self.assertTrue(score_native(text, ROW)["native_tool_call_pass"])
        wrong = text.replace('"N1"', '"N2"')
        self.assertFalse(score_native(wrong, ROW)["native_tool_call_pass"])
        scores = score_native("Reported only [N1]. Also [N2].", ROW)
        self.assertFalse(scores["citation_validity_pass"])
        self.assertEqual(scores["required_citation_recall"], 1)
        self.assertFalse(scores["native_tool_call_pass"])
        self.assertNotIn("native_tool_call_pass", score_output(text, ROW))

    def test_no_call_and_malformed_calls(self):
        row = dict(ROW, metadata={"tools": TOOLS, "tool_call": None})
        self.assertTrue(score_native("No record is available.", row)["native_no_call_pass"])
        for bad in ('<tool_call', '</tool_call>', '<tool_call>{}</tool_call>',
                    '<tool_call>{"name":"lookup","name":"other","arguments":{}}</tool_call>',
                    '<tool_call>{"name":"lookup","arguments":{}}</tool_call>' * 2):
            self.assertFalse(parse_native_call(bad)[0])
            self.assertFalse(score_native(bad, row)["native_no_call_pass"])

    def test_contract_validation(self):
        self.assertEqual(native_metadata(dict(ROW["metadata"], question="q", answer="a"))[1], CALL)
        for metadata in ({"tools": TOOLS}, {"tools": TOOLS, "tool_call": {"name": "missing", "arguments": {}}},
                         {"tools": TOOLS, "tool_call": None, "required_source_ids": ["missing"]}):
            with self.assertRaises(ValueError):
                native_metadata(dict(ROW, metadata=metadata))
        with self.assertRaises(ValueError):
            native_metadata(dict(ROW, tools=[]))

    def test_shared_grounded_release_contract(self):
        from .dataset_v2 import ROOT, read_release, to_messages
        from .eval_metrics import read_eval
        from .native_tools import native_messages

        self.assertEqual(read_eval(ROOT / "test.jsonl"), read_release()["test"])
        for rows in read_release().values():
            for row in rows:
                tools, call, _, _ = native_metadata(row)
                training = to_messages(row)
                self.assertEqual(native_messages(row), training["messages"][:-1])
                self.assertEqual(tools or None, training["tools"])
                if call is None:
                    scores = score_native(row["answer"], row)
                    self.assertTrue(scores["native_no_call_pass"])
                    self.assertTrue(scores["citation_validity_pass"])
                    self.assertEqual(scores["required_citation_recall"], 1)
                else:
                    import json
                    scores = score_native("<tool_call>" + json.dumps(call) + "</tool_call>", row)
                    self.assertTrue(scores["native_tool_call_pass"])


if __name__ == "__main__":
    unittest.main()
