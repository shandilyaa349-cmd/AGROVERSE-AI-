"""Run a local command against a newly migrated, disposable PostgreSQL database."""

import os
import re
import secrets
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))
    from app.core.config import get_settings
    settings = get_settings()
    runtime, admin = make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)
    if any(url.host not in {"localhost", "127.0.0.1", "::1"} for url in (runtime, admin)):
        raise RuntimeError("Only loopback PostgreSQL is permitted")
    name = "agro_qa_" + uuid.uuid4().hex
    control = create_engine(admin.set(database="postgres"), isolation_level="AUTOCOMMIT")
    created = False
    try:
        with control.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        created = True
        with tempfile.TemporaryDirectory(prefix="agro-qa-") as storage:
            env = {**os.environ, "APP_ENV": "test", "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
                   "DATABASE_ADMIN_URL": admin.set(database=name).render_as_string(hide_password=False),
                   "LOCAL_STORAGE_PATH": storage, "EMAIL_BACKEND": "local_inbox", "STORAGE_BACKEND": "local",
                   "AI_PROVIDER": "fallback", "AGROVERSE_AI_PROVIDER": "fallback",
                   "AGROVERSE_DISABLE_OLLAMA": "true", "OLLAMA_BASE_URL": "http://127.0.0.1:1",
                   "ASK_EMBEDDING_PROVIDER": "disabled", "TINYFISH_ENABLED": "false",
                   "ASK_ALLOW_PAID_PROVIDERS": "false",
                   "SEARXNG_BASE_URL": "",
                   "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "ASK_MCP_CLIENT_ENABLED": "false",
                   "MONITOR_SCHEDULER_ENABLED": "false", "DEMO_SEED_PASSWORD": "qa-" + secrets.token_urlsafe(24)}
            migration = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root / "backend",
                                       env=env, check=False, capture_output=True, text=True)
            if migration.returncode:
                safe = re.sub(r"(?i)(postgres(?:ql)?(?:\+\w+)?://)[^@\s]+@", r"\1[redacted]@", migration.stderr)
                details = [line for line in safe.splitlines() if any(word in line for word in
                           ("Error:", "Exception:", "SQL:", "CREATE INDEX", "ERROR:", "failed transaction"))]
                print("\n".join(details)[-5000:], file=sys.stderr)
                return migration.returncode
            command = sys.argv[1:] or ["-m", "pytest", "-q"]
            return subprocess.run([sys.executable, *command], cwd=root / "backend", env=env, check=False).returncode
    finally:
        if created:
            assert name.startswith("agro_qa_") and len(name) == 40
            with control.connect() as conn:
                conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        control.dispose()


if __name__ == "__main__":
    sys.exit(main())
