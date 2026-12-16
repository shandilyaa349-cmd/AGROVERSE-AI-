"""Exercise ASK knowledge controls against a disposable loopback QA database."""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))
    from app.core.config import get_settings
    from sqlalchemy.engine import make_url

    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV != "test" or any(url.host not in {"localhost", "127.0.0.1", "::1"}
                                         or not url.database.startswith("agro_qa_") for url in urls):
        raise RuntimeError("A disposable loopback QA database is required")
    for port in (8003, 3004):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    frontend = root / "frontend"
    suffix = uuid.uuid4().hex
    build = frontend / (".next-ask-qa-" + suffix)
    config = frontend / ("tsconfig.ask-qa-" + suffix + ".json")
    next_env = frontend / "next-env.d.ts"
    previous = next_env.read_bytes() if next_env.exists() else None
    env = {**os.environ, "AGROVERSE_SKIP_DEMO_SEED": "1", "CORS_ORIGINS": "http://127.0.0.1:3004",
           "ASK_QA_BUILD_DIR": build.name, "ASK_QA_TSCONFIG": config.name,
           "NEXT_PUBLIC_API_URL": "http://127.0.0.1:8003/api/v1", "NEXT_TELEMETRY_DISABLED": "1"}
    node = shutil.which("node")
    processes = []
    try:
        config.write_text(json.dumps({"extends": "./tsconfig.json"}))
        processes.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                           "--port", "8003", "--log-level", "error"], cwd=root / "backend", env=env))
        processes.append(subprocess.Popen([node, "node_modules/next/dist/bin/next", "dev", "--hostname", "127.0.0.1",
                                           "--port", "3004"], cwd=frontend, env=env))
        for _ in range(120):
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("A local QA server exited")
            try:
                urllib.request.urlopen("http://127.0.0.1:8003/health", timeout=1).close()
                with socket.create_connection(("127.0.0.1", 3004), timeout=1):
                    break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Local QA server startup timed out")
        body = json.dumps({"email": f"knowledge-{secrets.token_hex(6)}@example.com", "password": secrets.token_urlsafe(24),
                           "full_name": "Synthetic Tester", "org_name": "Synthetic Rice QA", "org_type": "buyer",
                           "country_code": "IN"}).encode()
        request = urllib.request.Request("http://127.0.0.1:8003/api/v1/auth/register", data=body,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            token = json.load(response)["access_token"]
        return subprocess.run([node, str(root / "tests/e2e/ask-knowledge-local.cjs")],
                              env={**env, "ASK_QA_TOKEN": token}, check=False).returncode
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
                else:
                    process.terminate()
                process.wait(timeout=15)
        if previous is not None:
            next_env.write_bytes(previous)
        config.unlink(missing_ok=True)
        if build.exists() and build.parent == frontend and build.name.startswith(".next-ask-qa-"):
            shutil.rmtree(build)


if __name__ == "__main__":
    raise SystemExit(main())
