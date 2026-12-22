"""Regression tests for the independent synthetic dataset release."""
import json
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path

from .dataset_validate import (
    DEFAULT_ROOT,
    EXPECTED_COUNTS,
    check_private_text,
    normalized_question,
    sha256,
    validate,
)


class PrototypeTests(unittest.TestCase):
    def test_release_and_language_balance(self):
        counts = validate()
        self.assertEqual({k: v["total"] for k, v in counts.items()}, EXPECTED_COUNTS)
        self.assertEqual(sum(v["total"] for v in counts.values()), 500)
        for split in counts.values():
            self.assertLessEqual(max(split["languages"].values()) - min(split["languages"].values()), 1)

    def test_generator_matches_release(self):
        generator = runpy.run_path(str(DEFAULT_ROOT.parent / "generate_prototype.py"))
        for split, rows in generator["build"]().items():
            actual = [json.loads(line) for line in
                      (DEFAULT_ROOT / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows, actual)

    def test_private_text_rejected(self):
        for value in ("contact@example.com", "+91 98765 43210", "password=sample",
                      "https://example.com", "sk-abcdefghijklmnop"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_private_text(value)
        check_private_text("Ask for a dated quote in INR per kg.")

    def test_normalization(self):
        self.assertEqual(normalized_question("  ＲICE  price? "), normalized_question("rice price?"))

    def test_tampering_and_cross_split_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "release"
            shutil.copytree(DEFAULT_ROOT, root)
            test_file = root / "test.jsonl"
            rows = [json.loads(line) for line in test_file.read_text(encoding="utf-8").splitlines()]
            train_first = json.loads((root / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
            rows[0]["question"] = train_first["question"]
            test_file.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                 encoding="utf-8", newline="\n")
            with self.assertRaisesRegex(ValueError, "hashes"):
                validate(root)
            manifest_file = root / "manifest.json"
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            manifest["sha256"]["test.jsonl"] = sha256(test_file)
            manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                validate(root)

    def test_family_and_privacy_checks_after_hash_update(self):
        for field, value, error in (("family", "stock", "Family crosses"),
                                    ("answer", "contact@example.com", "private")):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "release"
                shutil.copytree(DEFAULT_ROOT, root)
                path = root / "test.jsonl"
                lines = path.read_text(encoding="utf-8").splitlines()
                row = json.loads(lines[0])
                row[field] = value
                lines[0] = json.dumps(row, ensure_ascii=False)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
                manifest_path = root / "manifest.json"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest["sha256"]["test.jsonl"] = sha256(path)
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    validate(root)


if __name__ == "__main__":
    unittest.main()
