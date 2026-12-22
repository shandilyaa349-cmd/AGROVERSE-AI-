"""Validate the synthetic agricultural QA release without external dependencies."""
import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

DEFAULT_ROOT = Path(__file__).parent / "data" / "prototype_v1"
SPLITS = ("train", "validation", "test")
EXPECTED_COUNTS = {"train": 360, "validation": 60, "test": 80}
SOURCE_CATEGORIES = ("evidence", "pricing", "terms", "documents", "policy", "quality", "provenance", "privacy")
SOURCES = {
    f"authored-v1-{category}": {
        "kind": "synthetic_authored_guidance",
        "origin": "tools/agri_finetune/data/generate_prototype.py",
        "section": category,
        "external_evidence": False,
        "review": "automated_only",
    } for category in SOURCE_CATEGORIES
}
FIELDS = {"id", "question", "answer", "language", "family", "commodity",
          "source_id", "synthetic", "review_status"}

# Conservative screening for common contact details, identifiers and credentials.
# This cannot detect all personal information. Reject matches without logging text.
PRIVATE_PATTERNS = (
    re.compile(r"[\w.+-]+\s*@\s*[\w.-]+\.[\w-]+", re.UNICODE),
    re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE),
    re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)"),
    re.compile(r"\b(?:api[_ -]?key|password|secret|access[_ -]?token)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16})\b"),
)

def check_private_text(value: str) -> None:
    if any(pattern.search(value) for pattern in PRIVATE_PATTERNS):
        raise ValueError("Potential private or credential data rejected.")

def normalized_question(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(value.split())

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def validate(root: Path = DEFAULT_ROOT) -> dict:
    sources = json.loads((root / "sources.json").read_text(encoding="utf-8"))
    if sources != SOURCES:
        raise ValueError("Unexpected source registry.")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    files = [f"{split}.jsonl" for split in SPLITS] + ["sources.json"]
    if manifest.get("version") != 1 or manifest.get("sha256") != {name: sha256(root / name) for name in files}:
        raise ValueError("Manifest version or file hashes do not match.")
    ids, questions, family_splits = set(), set(), {}
    counts = {}
    for split in SPLITS:
        languages = Counter()
        lines = (root / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
        if len(lines) != EXPECTED_COUNTS[split]:
            raise ValueError(f"Unexpected {split} count.")
        for line_number, line in enumerate(lines, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or set(row) != FIELDS:
                    raise ValueError("Invalid fields.")
                if any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > 12000
                       for k in FIELDS - {"synthetic"}):
                    raise ValueError("Invalid text field.")
                for key in FIELDS - {"synthetic"}:
                    check_private_text(row[key])
                if row["synthetic"] is not True or row["review_status"] != "automated_only":
                    raise ValueError("Invalid labeling.")
                if row["source_id"] not in sources or row["language"] not in {"en", "hi", "hinglish"}:
                    raise ValueError("Invalid source or language.")
                key = normalized_question(row["question"])
                if row["id"] in ids or key in questions:
                    raise ValueError("Duplicate ID or normalized question.")
                if family_splits.setdefault(row["family"], split) != split:
                    raise ValueError("Family crosses splits.")
                ids.add(row["id"])
                questions.add(key)
                languages[row["language"]] += 1
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{split} line {line_number}: {exc}") from exc
        if set(languages) != {"en", "hi", "hinglish"}:
            raise ValueError(f"Missing language in {split}.")
        counts[split] = {"total": len(lines), "languages": dict(sorted(languages.items()))}
    return counts

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    print(json.dumps(validate(args.root), indent=2))

if __name__ == "__main__":
    main()
