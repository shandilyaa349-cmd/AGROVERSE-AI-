"""Write the first held-out example for each skill/language pair, without overwriting."""
import argparse
import json
from pathlib import Path

from . import phase3_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    phase3_data.check()
    seen = set()
    lines = []
    for line in (phase3_data.ROOT / "test.jsonl").read_bytes().splitlines(keepends=True):
        row = json.loads(line)
        key = row["skill"], row["language"]
        if key not in seen:
            seen.add(key)
            # The recorded paired evaluations used Windows CRLF JSONL.
            lines.append(line.rstrip(b"\r\n") + b"\r\n")
    with args.output.open("xb") as output:
        output.write(b"".join(lines))
    print(f"Wrote {len(lines)} held-out examples")


if __name__ == "__main__":
    main()
