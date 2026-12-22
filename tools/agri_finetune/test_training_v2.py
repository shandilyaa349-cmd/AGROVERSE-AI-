"""Offline contract tests for native tool encoding and warm-start identity."""
import json
import tempfile
import unittest
from pathlib import Path

from .data import encode_example, read_examples
from .native_tools import native_prompt
from .train import supervised_token_losses, warm_start_identity

try:
    import torch
except ImportError:
    torch = None


class TemplateFixture:
    """Character tokenizer with a small synthetic Qwen-style chat template."""
    chat_template = "synthetic"
    eos_token_id = 1

    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt, enable_thinking):
        assert tokenize and enable_thinking is False
        prompt = "tools=" + json.dumps(tools, sort_keys=True) + "\nuser=" + messages[0]["content"] + "\nassistant="
        if add_generation_prompt:
            return list(map(ord, prompt))
        target = messages[-1]
        if target.get("tool_calls"):
            body = "<tool_call>" + json.dumps(target["tool_calls"][0]["function"]) + "</tool_call>"
        else:
            body = target["content"]
        return list(map(ord, prompt + body + "<end>"))

    def decode(self, tokens, skip_special_tokens=False):
        return "".join(map(chr, tokens))


TOOL = {"type": "function", "function": {"name": "search", "parameters": {
    "type": "object", "properties": {"commodity": {"type": "string"}}, "required": ["commodity"]
}}}


class NativeEncodingTests(unittest.TestCase):
    def test_tool_target_and_prompt_match_evaluator(self):
        row = {"question": "Find rice", "answer": "unused target", "metadata": {
            "tools": [TOOL], "tool_call": {"name": "search", "arguments": {"commodity": "rice"}},
            "sources": [{"id": "S1", "text": "Synthetic note"}], "required_source_ids": ["S1"]
        }, "evidence": ["Synthetic evidence"]}
        tokenizer = TemplateFixture()
        prompt = native_prompt(tokenizer, row)
        encoded = encode_example(tokenizer, row, 5000, "qwen-tools")
        self.assertEqual(encoded["input_ids"][:len(prompt)], prompt)
        self.assertEqual(encoded["labels"][:len(prompt)], [-100] * len(prompt))
        text = tokenizer.decode(encoded["labels"][len(prompt):])
        self.assertIn('<tool_call>{"name": "search"', text)
        prompt_text = tokenizer.decode(prompt)
        self.assertIn("Synthetic evidence", prompt_text)
        self.assertIn("[S1] Synthetic note", prompt_text)
        self.assertNotIn("unused target", prompt_text)

    def test_answer_target_and_length_rejection(self):
        row = {"question": "Price?", "answer": "Unconfirmed. [S1]", "tools": [], "tool_call": None,
               "evidence": ["[S1] Synthetic note"]}
        encoded = encode_example(TemplateFixture(), row, 1000, "qwen-tools")
        self.assertTrue(TemplateFixture().decode([x for x in encoded["labels"] if x != -100])
                        .startswith("Unconfirmed. [S1]"))
        with self.assertRaisesRegex(ValueError, "exceeds max length"):
            encode_example(TemplateFixture(), row, 8, "qwen-tools")

    def test_reader_preserves_native_fields_and_rejects_invalid_call(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.jsonl"
            row = {"question": "Find rice", "answer": "unused", "tools": [TOOL],
                   "tool_call": {"name": "search", "arguments": {"commodity": "rice"}},
                   "evidence": ["Synthetic"]}
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            self.assertEqual(read_examples(path, "qwen-tools")[0], row)
            self.assertEqual(read_examples(path)[0], {"question": "Find rice", "answer": "unused"})
            row["tool_call"]["name"] = "missing"
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_examples(path, "qwen-tools")

    def test_template_that_drops_tool_calls_is_rejected(self):
        class BrokenTemplate(TemplateFixture):
            def apply_chat_template(self, messages, **kwargs):
                if not kwargs["add_generation_prompt"]:
                    messages = [messages[0], {"role": "assistant", "content": "no call"}]
                return super().apply_chat_template(messages, **kwargs)

        row = {"question": "Find rice", "answer": "", "tools": [TOOL],
               "tool_call": {"name": "search", "arguments": {"commodity": "rice"}}}
        with self.assertRaisesRegex(ValueError, "native Qwen tool calls"):
            encode_example(BrokenTemplate(), row, 5000, "qwen-tools")


class WarmStartIdentityTests(unittest.TestCase):
    def test_hash_tracks_adapter_and_rejects_invalid_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            config = path / "adapter_config.json"
            config.write_text(json.dumps({"peft_type": "LORA", "task_type": "CAUSAL_LM"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                warm_start_identity(path)
            weights = path / "adapter_model.safetensors"
            weights.write_bytes(b"synthetic weights")
            first = warm_start_identity(path)
            weights.write_bytes(b"changed weights")
            self.assertNotEqual(first, warm_start_identity(path))
            config.write_text(json.dumps({"peft_type": "OTHER", "task_type": "CAUSAL_LM"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                warm_start_identity(path)


@unittest.skipIf(torch is None, "optional torch dependency")
class SupervisedLossTests(unittest.TestCase):
    def test_selected_positions_match_full_shifted_loss(self):
        logits = torch.arange(2 * 5 * 7, dtype=torch.float32).reshape(2, 5, 7) / 10
        batch = {"input_ids": torch.zeros((2, 5), dtype=torch.long),
                 "attention_mask": torch.ones((2, 5), dtype=torch.long),
                 "labels": torch.tensor([[-100, -100, 2, 3, -100], [-100, 1, -100, 4, 5]])}

        class FixedModel:
            def __call__(self, *, logits_to_keep, **kwargs):
                from types import SimpleNamespace
                return SimpleNamespace(logits=logits.index_select(1, logits_to_keep))

        selected, labels = supervised_token_losses(FixedModel(), batch, torch)
        full = torch.nn.functional.cross_entropy(
            logits[:, :-1].reshape(-1, 7), batch["labels"][:, 1:].reshape(-1),
            ignore_index=-100, reduction="sum"
        )
        torch.testing.assert_close(selected.sum(), full)
        self.assertEqual(int((labels != -100).sum()), 5)


if __name__ == "__main__":
    unittest.main()
