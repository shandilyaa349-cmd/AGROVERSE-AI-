"""Vendor Cloudflare Python Worker wheels without relying on a host Pyodide venv."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
# Keep these in sync with the staging compatibility date and Cloudflare's Pywrangler.
PYODIDE = "cpython-3.14.2-emscripten-wasm32-musl"
PLATFORM = "wasm32-pyemscripten_2026_0"
INDEX = "https://index.pyodide.org/314.0.7"
SDK = "workers-runtime-sdk==1.9.7"
LOCK = ROOT / "backend/pylock.staging.toml"


def fingerprint() -> str:
    project = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))
    config = json.loads((ROOT / "backend/wrangler.staging.jsonc").read_text(encoding="utf-8"))
    if config.get("compatibility_date") != "2026-12-09" or "python_workers" not in config.get("compatibility_flags", []):
        raise RuntimeError("Review the Pyodide target before changing Worker compatibility settings")
    inputs = [project["project"]["dependencies"], PYODIDE, PLATFORM, INDEX, SDK]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def refresh_lock() -> None:
    digest = fingerprint()
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv is required to refresh the Worker lock")
    with tempfile.TemporaryDirectory(prefix="agro-worker-lock-") as temporary:
        work = Path(temporary)
        extra, lock = work / "sdk.txt", work / "pylock.toml"
        extra.write_text(SDK + "\n", encoding="utf-8")
        subprocess.run([uv, "python", "install", PYODIDE], check=True, stdout=subprocess.DEVNULL)
        subprocess.run([uv, "pip", "compile", str(ROOT / "backend/pyproject.toml"), str(extra),
                        "--python", PYODIDE, "--default-index", "https://pypi.org/simple",
                        "--extra-index-url", INDEX, "--index-strategy", "unsafe-best-match", "--no-build",
                        "--format", "pylock.toml", "-o", str(lock)], check=True, stdout=subprocess.DEVNULL)
        content = lock.read_text(encoding="utf-8")
        data = tomllib.loads(content)
        def check_urls(value):
            if isinstance(value, dict):
                for item in value.values():
                    check_urls(item)
            elif isinstance(value, list):
                for item in value:
                    check_urls(item)
            elif isinstance(value, str) and value.startswith("https://"):
                url = urlparse(value)
                if url.username or url.password or url.hostname not in {
                    "pypi.org", "files.pythonhosted.org", "index.pyodide.org", "cdn.jsdelivr.net"
                }:
                    raise RuntimeError(f"Unexpected package URL host in Worker lock: {url.hostname}")
        check_urls(data)
        content = "\n".join(line for line in content.splitlines() if not line.startswith("#")) + "\n"
        LOCK.write_text(f"# agroverse-staging-input-sha256={digest}\n" + content, encoding="utf-8")
    print("Updated staging Worker lock for review", flush=True)


def vendor(destination: Path) -> None:
    if destination.exists() and any(destination.iterdir()):
        raise RuntimeError("Worker vendor destination must be empty")
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv is required to vendor Python Worker dependencies")
    expected = f"# agroverse-staging-input-sha256={fingerprint()}"
    if not LOCK.is_file() or LOCK.read_text(encoding="utf-8").splitlines()[0] != expected:
        raise RuntimeError("Worker lock is missing or stale. Review and refresh it with --refresh-lock")
    subprocess.run([uv, "pip", "install", "--target", str(destination), "--python-platform", PLATFORM,
                    "--python-version", "3.14", "--extra-index-url", INDEX, "--index-strategy",
                    "unsafe-best-match", "--only-binary", ":all:", "--preview-features", "pylock", "-r", str(LOCK)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ("fastapi", "sqlalchemy", "pg8000", "reportlab", "openpyxl"):
        if not (destination / name).is_dir():
            raise RuntimeError(f"Missing Worker dependency: {name}")
    print("Vendored staging Python Worker dependencies", flush=True)


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit("Usage: vendor_staging_worker.py <empty destination> | --refresh-lock")
    if sys.argv[1] == "--refresh-lock":
        refresh_lock()
    else:
        vendor(Path(sys.argv[1]).resolve())
