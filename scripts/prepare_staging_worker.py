"""Prepare an isolated staging Worker directory without deploying it."""

import argparse
import shutil
import tempfile
from pathlib import Path

from vendor_staging_worker import vendor

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache", ".env*", "*.pem", "*.key")


def prepare(destination: Path, *, fresh_vendor: bool = True, copy_function=shutil.copy2) -> None:
    if any(destination.iterdir()):
        raise RuntimeError("Worker staging directory must be empty")
    for folder in (("app",) if fresh_vendor else ("app", "python_modules")):
        shutil.copytree(SOURCE / folder, destination / folder, ignore=IGNORE, copy_function=copy_function)
    if fresh_vendor:
        vendor(destination / "python_modules")
    for name in ("worker.py", "pyproject.toml", "wrangler.staging.jsonc", ".wranglerignore"):
        shutil.copy2(SOURCE / name, destination / name)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True, help="New directory for the staging artifact")
    output = parser.parse_args().output.resolve()
    if (output.exists() or not output.parent.is_dir()
            or any(output.is_relative_to(SOURCE / name) for name in ("app", "python_modules"))):
        raise SystemExit("Output must be a new directory in an existing parent")
    with tempfile.TemporaryDirectory(prefix=".agro-stage-", dir=output.parent) as temporary:
        stage = Path(temporary) / "worker"
        stage.mkdir()
        prepare(stage)
        stage.rename(output)
    print("Prepared staging Worker directory. No deployment was performed.")


if __name__ == "__main__":
    main()
