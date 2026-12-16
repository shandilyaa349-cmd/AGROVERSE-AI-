"""Run mypy and reject errors beyond the reviewed existing baseline."""

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "backend/mypy-baseline.json"
ERROR = re.compile(r"^(.+?\.py):\d+(?::\d+)?: error: (.+)$")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--record-baseline", action="store_true", help="Replace the baseline for explicit review")
    args = parser.parse_args()
    command = [sys.executable, "-m", "mypy", "app", "--ignore-missing-imports", "--explicit-package-bases",
               "--python-version", "3.12", "--no-error-summary", "--no-pretty", "--no-color-output"]
    result = subprocess.run(command, cwd=ROOT / "backend", capture_output=True, text=True, check=False)
    errors: collections.Counter[str] = collections.Counter()
    for line in result.stdout.splitlines():
        match = ERROR.match(line)
        if match:
            errors[f"{match[1].replace(chr(92), '/')}: {match[2]}"] += 1
    if result.returncode not in (0, 1) or (result.returncode == 1 and not errors):
        print("mypy could not complete", file=sys.stderr)
        print(result.stderr or result.stdout, file=sys.stderr)
        return 2
    if args.record_baseline:
        BASELINE.write_text(json.dumps(dict(sorted(errors.items())), indent=2) + "\n", encoding="utf-8")
        print(f"Recorded {sum(errors.values())} existing errors for review")
        return 0
    baseline = collections.Counter(json.loads(BASELINE.read_text(encoding="utf-8")))
    new = errors - baseline
    for message, count in sorted(new.items()):
        print(f"{count} × {message}")
    print(f"mypy found {sum(errors.values())} errors, {sum(new.values())} beyond the baseline")
    return int(bool(new))


if __name__ == "__main__":
    sys.exit(main())
