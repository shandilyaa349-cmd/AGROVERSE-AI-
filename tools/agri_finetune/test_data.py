"""Dependency-free checks for the training data pipeline."""
import tempfile
import unittest
from pathlib import Path

from .data import encode_example, read_examples, validate_splits


class FakeTokenizer:
    eos_token_id = 99
    chat_template = None

    def encode(self, text, add_special_tokens=True):
        return list(range(1, len(text) + 1))


class DataTests(unittest.TestCase):
    def test_synthetic_splits(self):
        root = Path(__file__).parent / "data"
        train, evaluation = read_examples(root / "train.jsonl"), read_examples(root / "eval.jsonl")
        validate_splits(train, evaluation)
        self.assertGreaterEqual(len(train), 10)

    def test_duplicate_and_invalid_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "examples.jsonl"
            path.write_text('{"question":"Rice?","answer":"A"}\n{"question":" rice? ","answer":"B"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                read_examples(path)
            path.write_text('{"question":"Rice?","answer":null}\n', encoding="utf-8")
            with self.assertRaises(TypeError):
                read_examples(path)

    def test_split_leakage_is_rejected(self):
        train = [{"question": "Rice?", "answer": "A"}, {"question": "Wheat?", "answer": "B"}]
        with self.assertRaises(ValueError):
            validate_splits(train, [{"question": " RICE? ", "answer": "C"}])

    def test_encoding_masks_prompt_and_bounds_length(self):
        encoded = encode_example(FakeTokenizer(), {"question": "Rice?", "answer": "Unknown"}, 12)
        self.assertLessEqual(len(encoded["input_ids"]), 12)
        self.assertEqual(encoded["input_ids"][-1], 99)
        self.assertEqual(encoded["labels"][0], -100)
        self.assertEqual(encoded["labels"][-1], 99)
        self.assertEqual(len(encoded["attention_mask"]), len(encoded["labels"]))


if __name__ == "__main__":
    unittest.main()
