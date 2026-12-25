"""Capture or verify the secret-scanned B02 working-tree source snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from check_secret_hygiene import PATTERNS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "b02"
EXCLUDED = {
    "docs/B02_BASELINE.md",
    "scripts/capture_b02_snapshot.py",
}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def scan(data: bytes, label: str) -> None:
    if any(pattern.search(data) for pattern in PATTERNS):
        raise RuntimeError(f"Potential credential in {label}; snapshot not written")


def untracked_files() -> dict[str, bytes]:
    files = {}
    for raw in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
        if not raw:
            continue
        name = raw.decode("utf-8", errors="surrogateescape").replace("\\", "/")
        if name in EXCLUDED or name.startswith("docs/evidence/b02/"):
            continue
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"Untracked path is not a regular file: {name}")
        if any(part == ".env" or part.startswith(".env.") or part.endswith((".pem", ".key", ".p12"))
               for part in Path(name).parts):
            raise RuntimeError(f"Private file excluded from source snapshot: {name}")
        data = path.read_bytes()
        scan(data, name)
        files[name] = data
    return dict(sorted(files.items()))


def source_state() -> tuple[bytes, dict[str, bytes], dict[str, str | None]]:
    patch = git("diff", "HEAD", "--binary", "--no-ext-diff", "--")
    scan(patch, "tracked Git diff")
    tracked = {}
    for raw in git("diff", "HEAD", "--name-only", "-z", "--").split(b"\0"):
        if raw:
            name = raw.decode("utf-8", errors="surrogateescape").replace("\\", "/")
            path = ROOT / name
            tracked[name] = digest(path.read_bytes()) if path.is_file() else None
    return patch, untracked_files(), dict(sorted(tracked.items()))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify current source matches the saved snapshot")
    args = parser.parse_args()
    patch, untracked, tracked = source_state()
    manifest_file = OUT / "manifest.json"
    if args.check:
        saved = json.loads(manifest_file.read_text(encoding="utf-8"))
        current = {name: digest(data) for name, data in untracked.items()}
        checks = {
            "base commit": saved["base_commit"] == git("rev-parse", "HEAD").decode().strip(),
            "tracked patch": saved["tracked_patch_sha256"] == digest(patch),
            "tracked files": saved["tracked_file_sha256"] == tracked,
            "untracked files": saved["untracked_file_sha256"] == current,
            "stored patch": digest((OUT / "tracked.patch").read_bytes()) == saved["tracked_patch_sha256"],
            "stored zip": digest((OUT / "untracked.zip").read_bytes()) == saved["untracked_zip_sha256"],
        }
        for label, passed in checks.items():
            print(f"{label}: {'PASS' if passed else 'FAIL'}")
        return int(not all(checks.values()))

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tracked.patch").write_bytes(patch)
    with ZipFile(OUT / "untracked.zip", "w") as archive:
        for name, data in untracked.items():
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    manifest = {
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "base_commit": git("rev-parse", "HEAD").decode().strip(),
        "branch": git("branch", "--show-current").decode().strip(),
        "tracked_patch_sha256": digest(patch),
        "tracked_file_sha256": tracked,
        "untracked_zip_sha256": digest((OUT / "untracked.zip").read_bytes()),
        "untracked_file_sha256": {name: digest(data) for name, data in untracked.items()},
        "excluded_audit_outputs": sorted(EXCLUDED) + ["docs/evidence/b02/*"],
    }
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Captured {len(tracked)} tracked changes and {len(untracked)} untracked files")
    print("High-confidence credential scan: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
