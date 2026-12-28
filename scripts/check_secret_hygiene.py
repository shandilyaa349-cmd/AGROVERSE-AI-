"""Scan tracked files for high-confidence credentials without printing values."""

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = tuple(re.compile(pattern) for pattern in (
    rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b",
    rb"\bsk-or-v1-[A-Za-z0-9]{40,}\b",
    rb"\b(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}\b",
    rb"\bAKIA[0-9A-Z]{16}\b",
    rb"\bre_[A-Za-z0-9_]{20,}\b",
    rb"\bAIza[A-Za-z0-9_-]{35}\b",
    rb"\bgsk_[A-Za-z0-9]{40,}\b",
    rb"\bnvapi-[A-Za-z0-9_-]{30,}\b",
    rb"\bxox[baprs]-[A-Za-z0-9-]{16,}\b",
    rb"\bwhsec_[A-Za-z0-9+/=_-]{16,}(?![A-Za-z0-9+/=_-])",
    rb"\brediss?://[^:\s/]+:[^@\s]{12,}@[A-Za-z0-9.-]+",
    rb"\bpostgres(?:ql)?(?:\+[A-Za-z0-9_]+)?://[^:\s/]+:[^@\s]{12,}@(?!127\.0\.0\.1|localhost|postgres\b)[A-Za-z0-9.-]+",
    rb"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----",
))


def _repo_paths(root: Path) -> list[bytes]:
    tracked = subprocess.check_output(["git", "ls-files", "--cached", "-z"], cwd=root).split(b"\0")
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=root
    ).split(b"\0")
    seen: set[bytes] = set()
    ordered: list[bytes] = []
    for raw in (*tracked, *untracked):
        if raw and raw not in seen:
            seen.add(raw)
            ordered.append(raw)
    return ordered


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    findings = 0
    for raw in _repo_paths(root):
        path = root / raw.decode("utf-8", errors="surrogateescape")
        if not path.is_file() or path.is_symlink():
            continue
        # Skip documentation fixtures / compiled binaries larger than 2 MiB
        if path.stat().st_size > 2 * 1024 * 1024:
            continue
        for number, line in enumerate(path.read_bytes().splitlines(), 1):
            if any(pattern.search(line) for pattern in PATTERNS):
                print(f"Potential credential: {path.relative_to(root)}:{number}")
                findings += 1
    print(f"Secret scan found {findings} potential credentials")
    return int(findings > 0)


if __name__ == "__main__":
    sys.exit(main())
