"""Run local Playwright acceptance inside run_isolated_qa.py's disposable DB."""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from app.core.config import get_settings

    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV != "test" or any(
        url.host not in {"localhost", "127.0.0.1", "::1"}
        or not (url.database or "").startswith("agro_qa_") for url in urls
    ):
        raise RuntimeError("Run through run_isolated_qa.py with a disposable loopback database")
    for port in (8003, 3031):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node is required")
    env = {**os.environ, "CORS_ORIGINS": "http://127.0.0.1:3031", "FRONTEND_URL": "http://127.0.0.1:3031",
           "E2E_BACKEND_URL": "http://127.0.0.1:8003", "E2E_FRONTEND_URL": "http://127.0.0.1:3031",
           "E2E_DEMO_PASSWORD": os.environ["DEMO_SEED_PASSWORD"], "NEXT_PUBLIC_API_URL": "http://127.0.0.1:8003/api/v1",
           "TURNSTILE_ENFORCE": "false", "TURNSTILE_SITE_KEY": "", "TURNSTILE_SECRET_KEY": "",
           "SEARXNG_BASE_URL": "", "TINYFISH_STAGING_INTEGRATION": "0", "ASK_MCP_SERVER_ENABLED": "false",
           "ASK_PUBLIC_WEB_ENABLED": "false",
           "OUTREACH_DELIVERY_ENABLED": "false", "ASK_WORKER_POLL_SECONDS": "1", "NEXT_TELEMETRY_DISABLED": "1"}
    processes = []
    with tempfile.TemporaryDirectory(prefix="agro-acceptance-") as temporary:
        env["E2E_ARTIFACT_DIR"] = temporary
        try:
            commands = [
                ([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8003"], ROOT / "backend"),
                ([sys.executable, "-m", "app.ask_worker"], ROOT / "backend"),
                ([node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3031"], ROOT / "frontend"),
            ]
            for command, cwd in commands:
                processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            for endpoint in ("http://127.0.0.1:8003/ready", "http://127.0.0.1:3031/"):
                for _ in range(120):
                    if any(p.poll() is not None for p in processes):
                        raise RuntimeError("A local acceptance process exited before readiness")
                    try:
                        with urllib.request.urlopen(endpoint, timeout=2):
                            break
                    except (OSError, urllib.error.URLError):
                        time.sleep(1)
                else:
                    raise RuntimeError("Local acceptance readiness timed out")
            cli = ROOT / "tests/e2e/node_modules/@playwright/test/cli.js"
            process = subprocess.Popen([node, str(cli), "test", "--reporter=list", "--output", temporary, *sys.argv[1:]],
                                       cwd=ROOT / "tests/e2e", env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, bufsize=1)
            try:
                for line in process.stdout:
                    line = line.replace(env["E2E_DEMO_PASSWORD"], "[redacted]")
                    line = re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[redacted JWT]", line)
                    print(line, end="", flush=True)
                return process.wait()
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    sys.exit(main())
