"""Dry-run the staging Worker in a clean local copy. Never deploys."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def link_or_copy(source, destination):
    """Reuse read-only bundle inputs on the same filesystem when possible."""
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)
    return destination


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh-vendor", action="store_true", help="Resolve fresh Pyodide wheels with uv")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = root / "backend"
    node = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
    wrangler = os.environ.get("WRANGLER_JS")
    if not wrangler or not Path(wrangler).is_file():
        raise SystemExit("Set WRANGLER_JS to the local wrangler/bin/wrangler.js path.")
    if not args.fresh_vendor and not all((source / "python_modules" / name).is_dir()
                                         for name in ("fastapi", "sqlalchemy", "pg8000", "reportlab", "openpyxl")):
        raise SystemExit("Worker dependencies are missing. Run pywrangler sync in backend first.")
    with tempfile.TemporaryDirectory(prefix=".worker-build-", dir=source) as temporary:
        stage = Path(temporary)
        from prepare_staging_worker import prepare

        prepare(stage, fresh_vendor=args.fresh_vendor, copy_function=link_or_copy)
        env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "WRANGLER_HIDE_BANNER": "true", "CI": "true"}
        for key in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_KEY", "CLOUDFLARE_EMAIL"):
            env.pop(key, None)
        command = [node, wrangler, "deploy", "--dry-run", "--config", "wrangler.staging.jsonc",
                   "--outdir", str(stage / "output")]
        timeout = min(1200, max(120, int(os.getenv("WORKER_DRY_RUN_TIMEOUT_SECONDS", "300"))))
        try:
            result = subprocess.run(command, cwd=stage, env=env, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise SystemExit(f"Local Wrangler dry-run exceeded {timeout} seconds.") from None
        if result.returncode:
            raise SystemExit(result.returncode)
        files = [p for p in (stage / "output").rglob("*") if p.is_file()]
        print("Dry-run output files", len(files), "bytes", sum(p.stat().st_size for p in files))


if __name__ == "__main__":
    main()
