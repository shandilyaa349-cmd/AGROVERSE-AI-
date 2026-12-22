"""Independent offline checks for training data boundaries, using synthetic fixtures."""
import json
import tempfile
import unittest
from pathlib import Path

from .data import encode_example, read_examples, validate_splits


class TrainingDataSecurityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "synthetic.jsonl"

    def write_rows(self, *rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_casefold_and_whitespace_cannot_hide_split_overlap(self):
        train = [{"question": "Straße  Rice?", "answer": "Synthetic A"},
                 {"question": "Wheat?", "answer": "Synthetic B"}]
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_splits(train, [{"question": " STRASSE\tRICE? ", "answer": "Synthetic C"}])

    def test_extra_fields_are_not_forwarded_to_training(self):
        self.write_rows({"question": "Synthetic rice?", "answer": "Sample", "email": "fixture@example.invalid"})
        self.assertEqual(read_examples(self.path), [{"question": "Synthetic rice?", "answer": "Sample"}])

    def test_invalid_and_oversized_rows_do_not_echo_content(self):
        marker = "SYNTHETIC_PRIVATE_MARKER"
        for row in ({"question": marker, "answer": "x" * 12001},
                    {"question": marker}, {"question": marker, "answer": " "}):
            with self.subTest(fields=list(row)):
                self.write_rows(row)
                with self.assertRaises(ValueError) as error:
                    read_examples(self.path)
                self.assertNotIn(marker, str(error.exception))

    def test_excessive_line_is_rejected(self):
        self.path.write_text('"' + 'x' * 30001 + '"\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "size limit"):
            read_examples(self.path)

    def test_duplicate_within_file_is_rejected(self):
        self.write_rows({"question": "Rice?", "answer": "A"},
                        {"question": " RICE? ", "answer": "B"})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            read_examples(self.path)

    def test_missing_eos_fails_closed(self):
        class NoEosTokenizer:
            eos_token_id = None

        with self.assertRaises(ValueError):
            encode_example(NoEosTokenizer(), {"question": "Rice?", "answer": "Sample"}, 32)
