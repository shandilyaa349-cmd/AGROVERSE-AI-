"""Export local text-only agricultural splits for TRL without cloud access."""

import argparse
import hashlib
import json
from pathlib import Path

from .data import read_examples, validate_splits


def load_text_rows(path: Path, exclude_tools: bool = False) -> list[dict[str, str]]:
    validated = read_examples(path)
    raw = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    result = []
    for example, row in zip(validated, raw, strict=True):
        evidence = row.get("evidence", [])
        if row.get("tool_call") or row.get("tools"):
            if exclude_tools:
                continue
            raise ValueError("Tool examples require a tool-aware training pipeline.")
        if not isinstance(evidence, list) or not all(isinstance(item, str) for item in evidence):
            raise ValueError("Evidence must be a list of strings.")
        parts = ["Question:\n" + example["question"]]
        if evidence:
            parts.append("Evidence:\n" + "\n".join(evidence))
        parts.append("Answer:\n" + example["answer"])
        result.append({"text": "\n\n".join(parts)})
    return result


def export_splits(train: Path, validation: Path, output: Path, exclude_tools: bool = False) -> dict:
    if train.resolve() == validation.resolve():
        raise ValueError("Training and validation must be distinct files.")
    if any(path.name.casefold().startswith("test") for path in (train, validation)):
        raise ValueError("Keep held-out test files out of training exports.")
    train_rows, validation_rows = read_examples(train), read_examples(validation)
    validate_splits(train_rows, validation_rows)
    splits = {"train": load_text_rows(train, exclude_tools), "validation": load_text_rows(validation, exclude_tools)}
    if len(splits["train"]) < 2 or not splits["validation"]:
        raise ValueError("Insufficient text examples after filtering.")
    output.mkdir(parents=True, exist_ok=False)
    manifest = {"format": "trl-text-v1", "splits": {}}
    for name, rows in splits.items():
        data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")
        (output / f"{name}.jsonl").write_bytes(data)
        original = train_rows if name == "train" else validation_rows
        manifest["splits"][name] = {"rows": len(rows), "excluded_tool_rows": len(original) - len(rows),
                                    "sha256": hashlib.sha256(data).hexdigest()}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--exclude-tool-examples", action="store_true")
    args = parser.parse_args()
    print(json.dumps(export_splits(args.train, args.validation, args.output, args.exclude_tool_examples), indent=2))


if __name__ == "__main__":
    main()
