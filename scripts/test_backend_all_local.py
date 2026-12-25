"""Run the backend and its local integration tests in their required environments.

Run with backend/.venv's Python. External staging and billable tests remain
reported by the standard suite. No provider credentials are needed for local runs.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager, nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def local_environment():
    env = os.environ.copy()
    ocr = ROOT / "tmp" / "ocr-tools" / "tesseract"
    if (ocr / "tesseract.exe").is_file():
        env["PATH"] = str(ocr) + os.pathsep + env["PATH"]
        env["TESSDATA_PREFIX"] = str(ocr / "tessdata")
    if not shutil.which("pdftoppm", path=env["PATH"]):
        for folder in (Path.home() / ".cache" / "codex-runtimes").glob(
                "*/dependencies/native/poppler/Library/bin"):
            if (folder / "pdftoppm.exe").is_file():
                env["PATH"] = str(folder) + os.pathsep + env["PATH"]
                break
    env["PYTEST_ADDOPTS"] = "-W error -rs"
    env["ASK_ALLOW_PAID_PROVIDERS"] = "false"
    env["TINYFISH_STAGING_INTEGRATION"] = "0"
    for key in tuple(env):
        if key.startswith("AGROVERSE_ISOLATED_"):
            del env[key]
    env.pop("AGROVERSE_RUN_LIVE_OLLAMA", None)
    return env


def check_group_prerequisites(key, env):
    if key == "backend":
        for executable in ("pdftoppm", "tesseract"):
            if not shutil.which(executable, path=env["PATH"]):
                raise RuntimeError(f"Local {executable} is missing. Install it or add it to PATH.")
    required = []
    if key in {"native", "phase4", "phase5", "embeddings"}:
        required.append(Path("D:/pgsql16/bin/initdb.exe"))
    if key == "native":
        required.extend((ROOT / "artifacts/agri-qwen-grounded-v3-f16.gguf",
                         ROOT / "tmp/phase3-llama-b13595/bin/llama-server.exe"))
    if key in {"phase4", "embeddings"}:
        required.extend((ROOT / "tmp/phase4-venv/Scripts/python.exe",
                         ROOT / "tmp/phase4-model-ready/model.safetensors"))
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"Local integration prerequisite missing: {path}")


def ollama_ready():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as response:
            models = json.load(response).get("models")
    except OSError:
        return False
    if not models:
        raise RuntimeError("No local Ollama model is installed.")
    return True


@contextmanager
def local_ollama():
    if ollama_ready():
        yield
        return
    executable = shutil.which("ollama")
    if not executable:
        raise RuntimeError("Ollama is unavailable. Install Ollama or start its local service.")
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
    if Path("D:/Ollama/Models/manifests/registry.ollama.ai/library/qwen2.5/1.5b").is_file():
        env.setdefault("OLLAMA_MODELS", "D:/Ollama/Models")
    print("Starting temporary loopback Ollama server", flush=True)
    server = subprocess.Popen([executable, "serve"], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        deadline = time.monotonic() + 45
        while not ollama_ready():
            if server.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("Ollama failed to start on port 11434. Check the local model directory.")
            time.sleep(0.5)
        yield
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def run_group(name, command, env, report, allow_skips=False):
    group_env = {**env, "PYTEST_ADDOPTS": env["PYTEST_ADDOPTS"] + f' "--junitxml={report.as_posix()}"'}
    group_env["AGROVERSE_QA_MANIFEST"] = str(report.with_suffix(".json"))
    print(f"\nRunning {name}", flush=True)
    result = subprocess.run(command, cwd=ROOT, env=group_env, check=False)
    if result.returncode or not report.exists():
        return False
    cases = ET.parse(report).findall(".//testcase")
    skipped_cases = [case for case in cases if case.find("skipped") is not None]
    skipped = len(skipped_cases)
    external = ("test_staging_schema_contract", "test_tinyfish_research")
    unexpected = [case for case in skipped_cases if not allow_skips
                  or not any(name in case.get("classname", "") for name in external)]
    manifest = report.with_suffix(".json")
    if not manifest.exists() or len(json.loads(manifest.read_text())) != len(cases):
        print(f"{name} did not report every selected test.")
        return False
    if not cases or unexpected:
        print(f"{name} did not complete all its tests ({skipped} skipped).", flush=True)
        return False
    print(f"{name} finished with {len(cases)} tests and {skipped} skips.", flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", choices=("backend", "ollama", "native", "phase4", "phase5", "embeddings"))
    args = parser.parse_args()
    env = local_environment()
    selected = set(args.only or ("backend", "ollama", "native", "phase4", "phase5", "embeddings"))
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell and selected.intersection({"native", "phase4", "phase5", "embeddings"}):
        raise RuntimeError("PowerShell is required for the disposable cluster scripts.")
    python = sys.executable
    base = [python, str(SCRIPTS / "test_backend_isolated.py")]
    backend_args = [
        "--ignore=tests/test_local_ollama_e2e.py",
        "--ignore=tests/test_native_core_live.py",
        "--ignore=tests/test_phase4_native_workflows.py",
        "--ignore=tests/test_phase4_pgvector_local.py",
        "--ignore=tests/test_phase5_rag_pgvector.py",
    ]
    def cluster(script, *args):
        # Scope the policy to this child process so local scripts can run on
        # Windows installations that disable script execution by default.
        policy = ["-ExecutionPolicy", "Bypass"] if os.name == "nt" else []
        return [shell, "-NoProfile", *policy, "-File", str(SCRIPTS / script), *args]

    groups = [
        ("backend", "Backend and OCR", base + backend_args, env, True),
        ("ollama", "Ollama", base + ["tests/test_local_ollama_e2e.py"],
         {**env, "AGROVERSE_RUN_LIVE_OLLAMA": "1"}, False),
        ("native", "Native GGUF", cluster("test_phase3_isolated.ps1", "-Native"), env, False),
        ("phase4", "Phase 4 pgvector", cluster("test_phase4_pgvector.ps1"), env, False),
        ("phase5", "Phase 5 pgvector", cluster("test_phase5_rag_pgvector.ps1"), env, False),
        ("embeddings", "Phase 5 real embeddings", cluster("test_phase5_rag_pgvector.ps1", "-RealEmbeddings"), env, False),
    ]
    with tempfile.TemporaryDirectory(prefix="agro-test-reports-") as tmp:
        folder = Path(tmp)
        if not args.only or len(selected) == len(groups):
            inventory = folder / "inventory.json"
            collection = subprocess.run(
                [python, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT / "backend",
                env={**env, "AGROVERSE_QA_MANIFEST": str(inventory)}, stdout=subprocess.PIPE, check=False,
            )
            if collection.returncode or not inventory.exists():
                raise RuntimeError("Could not collect the backend test inventory. Run pytest --collect-only.")
            expected = set(json.loads(inventory.read_text()))
            print(f"Full run selected {len(expected)} unique tests across {len(groups)} groups.", flush=True)
        else:
            expected = set()
        results = []
        for key, name, command, group_env, allow in groups:
            if key not in selected:
                continue
            try:
                check_group_prerequisites(key, group_env)
                with local_ollama() if key == "ollama" else nullcontext():
                    results.append(run_group(name, command, group_env, Path(tmp) / f"{key}.xml", allow))
            except (RuntimeError, OSError, ET.ParseError) as exc:
                print(f"{name} could not run: {exc}", file=sys.stderr, flush=True)
                results.append(False)
        if expected:
            covered = set()
            skips = 0
            for key in selected:
                manifest = folder / f"{key}.json"
                if manifest.exists():
                    covered.update(json.loads(manifest.read_text()))
                report = folder / f"{key}.xml"
                if report.exists():
                    skips += len(ET.parse(report).findall(".//testcase/skipped"))
            missing = expected - covered
            print(f"Selected {len(expected & covered)}/{len(expected)} unique tests. "
                  f"{len(missing)} unselected, {skips} skipped.")
            if missing:
                print("Missing tests:", *sorted(missing)[:15], sep="\n")
                return 1
            if all(results):
                print(f"{len(expected) - skips} unique tests passed, {skips} skipped.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None
