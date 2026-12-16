"""Run browser checks inside run_isolated_qa.py's disposable database."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
base = "http://127.0.0.1:8003"


def post(path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def main():
    from app.core.config import get_settings
    from sqlalchemy.engine import make_url

    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV != "test" or any(
        url.host not in {"localhost", "127.0.0.1", "::1"} or not url.database.startswith("agro_qa_")
        for url in urls
    ):
        raise RuntimeError("A disposable loopback QA database is required")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 8003))
    env = {**os.environ, "AGROVERSE_SKIP_DEMO_SEED": "1"}
    if os.environ.get("PERF_SEED_CATALOG") == "1":
        env.pop("AGROVERSE_SKIP_DEMO_SEED", None)
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                               "--port", "8003", "--log-level", "error"], cwd=root / "backend", env=env)
    try:
        for _ in range(120):
            if server.poll() is not None:
                raise RuntimeError("Local API exited before startup")
            try:
                urllib.request.urlopen(base + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Local API startup timed out")
        import secrets
        session = post("/api/v1/auth/register", {"email": f"perf-{secrets.token_hex(6)}@example.com",
                       "password": secrets.token_urlsafe(24), "full_name": "Performance Tester",
                       "org_name": "Synthetic QA Buyer", "org_type": "buyer", "country_code": "IN"})
        token = session["access_token"]
        conversation = post("/api/ask/conversations", {"title": "Synthetic history"}, token)["id"]
        from app.core.database import AdminSessionLocal, set_rls_context
        from app.models import AskConversation, AskMessage
        with AdminSessionLocal() as db:
            import uuid
            set_rls_context(db, role="system", bypass=True)
            conv = db.get(AskConversation, uuid.UUID(conversation))
            now = datetime.now(UTC)
            for n in range(53):
                db.add(AskMessage(conversation_id=conv.id, organization_id=conv.organization_id,
                                  role="user", content=f"Synthetic message {n:02}",
                                  created_at=now + timedelta(seconds=n)))
            db.commit()
        node = os.environ.get("PERF_NODE", r"C:\Program Files\nodejs\node.exe")
        return subprocess.run([node, str(root / "tests/e2e/perf-real-local.cjs")], check=False,
                              env={**env, "PERF_TOKEN": token, "PERF_CONVERSATION": conversation}).returncode
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    sys.exit(main())
