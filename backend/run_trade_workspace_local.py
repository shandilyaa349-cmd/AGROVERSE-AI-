"""Run trade workflow tests in a disposable local PostgreSQL database."""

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

from app.core.config import get_settings


def main() -> int:
    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL)
    for url in (runtime, admin):
        if url.host not in {"127.0.0.1", "localhost"} or url.port != 5439 or not url.drivername.startswith("postgresql"):
            raise RuntimeError("Tests require local PostgreSQL on port 5439.")
    if not runtime.username or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", runtime.username):
        raise RuntimeError("Invalid local runtime role.")
    name = "agro_trade_test_" + uuid.uuid4().hex
    engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    created = False
    try:
        with engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
            created = True
        with tempfile.TemporaryDirectory(prefix="agro-trade-test-") as storage:
            env = os.environ.copy()
            env.pop("AGROVERSE_SKIP_DEMO_SEED", None)
            env.update({
                "APP_ENV": "test", "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
                "DATABASE_ADMIN_URL": admin.set(database=name).render_as_string(hide_password=False),
                "EMAIL_BACKEND": "local_inbox", "STORAGE_BACKEND": "local", "LOCAL_STORAGE_PATH": storage,
                "LOCAL_EMAIL_INBOX_PATH": storage, "AI_PROVIDER": "fallback",
                "AGROVERSE_DISABLE_OLLAMA": "true",
                "MONITOR_SCHEDULER_ENABLED": "false", "TURNSTILE_ENFORCE": "false",
                "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "TINYFISH_ENABLED": "false",
                "FAOSTAT_LIVE_ENABLED": "false", "UN_COMTRADE_PUBLIC_PREVIEW_ENABLED": "false",
                "DEMO_SEED_PASSWORD": secrets.token_urlsafe(24),
            })
            root = Path(__file__).resolve().parent
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True, timeout=180)
            isolated = create_engine(admin.set(database=name), isolation_level="AUTOCOMMIT")
            try:
                with isolated.connect() as conn:
                    role = runtime.username
                    for statement in (
                        f'GRANT USAGE ON SCHEMA public TO "{role}"',
                        f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"',
                        f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"',
                    ):
                        conn.execute(text(statement))
            finally:
                isolated.dispose()
            default_tests = ["tests/test_trade_workspace.py",
                 "tests/test_atomic_trade_writes.py", "tests/test_state_machine.py",
                 "tests/test_backend_api.py", "tests/test_marketplace_upgrades.py", "tests/test_finder_api.py",
                 "tests/test_security_integration.py::test_tenant_isolation_id_swapping_and_role_escalation",
                 "tests/test_security_integration.py::test_privacy_export_and_deletion_with_lawful_retention"]
            return subprocess.run(
                [sys.executable, "-m", "pytest", *(sys.argv[1:] or default_tests), "-v", "--tb=short"],
                cwd=root, env=env, timeout=240,
            ).returncode
    finally:
        if created:
            with engine.connect() as conn:
                conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                                  "WHERE datname = :name AND pid <> pg_backend_pid()"), {"name": name})
                conn.execute(text(f'DROP DATABASE "{name}"'))
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
