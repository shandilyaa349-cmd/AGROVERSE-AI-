import json
import tempfile
import unittest
from pathlib import Path

from .export_trl import export_splits, load_text_rows


class ExportTrlTests(unittest.TestCase):
    def test_export_preserves_evidence_and_separates_splits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            train, validation = root / "train.jsonl", root / "validation.jsonl"
            train.write_text('\n'.join(json.dumps(row) for row in [
                {"question": "Rice?", "answer": "Unknown [S1]", "evidence": ["[S1] No price"]},
                {"question": "Wheat?", "answer": "Check source"},
            ]), encoding="utf-8")
            validation.write_text('{"question":"Onions?","answer":"Unknown"}', encoding="utf-8")
            manifest = export_splits(train, validation, root / "out")
            self.assertEqual(manifest["splits"]["train"]["rows"], 2)
            self.assertIn("[S1] No price", json.loads((root / "out/train.jsonl").read_text().splitlines()[0])["text"])
            with self.assertRaises(FileExistsError):
                export_splits(train, validation, root / "out")

    def test_tool_examples_and_test_split_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tool = root / "tools.jsonl"
            tool.write_text('{"question":"Call?","answer":"Yes","tool_call":{"name":"x"}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_text_rows(tool)
            with self.assertRaises(ValueError):
                export_splits(root / "test.jsonl", root / "validation.jsonl", root / "out")
