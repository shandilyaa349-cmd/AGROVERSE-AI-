"""Run via backend/.venv/Scripts/python.exe scripts/run_isolated_qa.py ../scripts/b05_benchmark.py."""
import os
import subprocess
import sys
import time
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from socket import socket

from sqlalchemy.engine import make_url


def main():
    if os.environ.get("APP_ENV") != "test":
        raise RuntimeError("Use run_isolated_qa.py")
    urls = [make_url(os.environ[key]) for key in ("DATABASE_URL", "DATABASE_ADMIN_URL")]
    if not urls[0].database or not urls[0].database.startswith("agro_qa_") or any(
        u.host != "127.0.0.1" or u.port != 5439 or u.query or u.database != urls[0].database for u in urls
    ):
        raise RuntimeError("Requires an isolated loopback QA database")
    with socket() as probe:
        probe.bind(("127.0.0.1", 8004))
    with urllib.request.urlopen("http://127.0.0.1:3001/ask", timeout=10):
        pass
    env = dict(os.environ, CORS_ORIGINS="http://127.0.0.1:3001", FRONTEND_URL="http://127.0.0.1:3001",
               ASK_WORKER_POLL_SECONDS="2", OUTREACH_DELIVERY_ENABLED="false", ASK_PUBLIC_WEB_ENABLED="false",
               AGROVERSE_SKIP_DEMO_SEED="1")
    folder = Path(__file__).resolve().parents[1] / "tests/e2e"
    with ExitStack() as stack:
        children = []
        for args in (["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8004"], ["app.ask_worker"]):
            child = subprocess.Popen([sys.executable, "-m", *args], env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            children.append(child)
            stack.callback(child.wait, 15)
            stack.callback(child.terminate)
        for _ in range(90):
            if any(p.poll() is not None for p in children):
                raise RuntimeError("B05 local service exited")
            try:
                with urllib.request.urlopen("http://127.0.0.1:8004/ready", timeout=2):
                    break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("B05 readiness timed out")
        for command in (["b05.cjs", "--api"], ["b05-visible.cjs"], ["b05.cjs", "--rfq"], ["b05.cjs", "--burst"], ["b05-summary.cjs"]):
            subprocess.run(["node", *command], cwd=folder, check=True)
            if command == ["b05-visible.cjs"]:
                time.sleep(61)


if __name__ == "__main__":
    main()
