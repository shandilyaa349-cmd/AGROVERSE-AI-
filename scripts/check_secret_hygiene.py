"""Scan tracked files for high-confidence credentials without printing values."""

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = tuple(re.compile(pattern) for pattern in (
    rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b",
    rb"\b(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}\b",
    rb"\bAKIA[0-9A-Z]{16}\b",
    rb"\bre_[A-Za-z0-9_]{20,}\b",
    rb"\bAIza[A-Za-z0-9_-]{35}\b",
    rb"\bgsk_[A-Za-z0-9]{40,}\b",
    rb"\bxox[baprs]-[A-Za-z0-9-]{16,}\b",
    rb"\bwhsec_[A-Za-z0-9+/=]{16,}\b",
    rb"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----",
))


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    paths = subprocess.check_output(["git", "ls-files", "--cached", "-z"], cwd=root).split(b"\0")
    findings = 0
    for raw in paths:
        if not raw:
            continue
        path = root / raw.decode("utf-8", errors="surrogateescape")
        if not path.is_file() or path.is_symlink():
            continue
        for number, line in enumerate(path.read_bytes().splitlines(), 1):
            if any(pattern.search(line) for pattern in PATTERNS):
                print(f"Potential credential: {path.relative_to(root)}:{number}")
                findings += 1
    print(f"Secret scan found {findings} potential credentials")
    return int(findings > 0)


if __name__ == "__main__":
    sys.exit(main())
