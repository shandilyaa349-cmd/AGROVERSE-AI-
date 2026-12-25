"""Run backend migrations, lint and pytest on a disposable loopback PostgreSQL database.

Invoke with backend/.venv's Python from the repository root. The source database
is never changed; only a randomly named agro_qa_* database is created and removed.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))


def _source_urls():
    from app.core.config import get_settings

    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL)
    if (settings.APP_ENV not in {"development", "test"}
            or any(url.host not in {"127.0.0.1", "localhost"} or url.port != 5439
                   for url in (runtime, admin))
            or not runtime.database or runtime.database != admin.database
            or not re.fullmatch(r"[a-z_][a-z0-9_]*", runtime.username or "")):
        raise RuntimeError("A configured, non-production loopback PostgreSQL database on port 5439 is required")
    return runtime, admin


def _run(args: list[str], env: dict[str, str]) -> int:
    result = subprocess.run(args, cwd=BACKEND, env=env, check=False)
    return result.returncode


def main() -> int:
    # Load the same backend/.env as the application and Alembic.
    os.chdir(BACKEND)
    runtime, admin = _source_urls()
    from app.core.config import get_settings
    from local_postgres import ensure_local_postgres

    ensure_local_postgres(get_settings())
    name = "agro_qa_" + uuid.uuid4().hex[:12]
    postgres = create_engine(admin.set(database="postgres"), isolation_level="AUTOCOMMIT")
    created = False
    try:
        with postgres.connect() as db:
            db.execute(text(f'CREATE DATABASE "{name}"'))
            created = True
            db.execute(text(f'GRANT ALL PRIVILEGES ON DATABASE "{name}" TO "{runtime.username}"'))
        qa_admin = create_engine(admin.set(database=name), isolation_level="AUTOCOMMIT")
        try:
            with qa_admin.connect() as db:
                db.execute(text(f'GRANT USAGE, CREATE ON SCHEMA public TO "{runtime.username}"'))
        finally:
            qa_admin.dispose()

        env = os.environ.copy()
        env.update({
            "APP_ENV": "test",
            "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
            "DATABASE_ADMIN_URL": admin.set(database=name).render_as_string(hide_password=False),
            "DEMO_SEED_PASSWORD": secrets.token_urlsafe(32),
            "RUN_LISTING_DB_TESTS": "1",
            "ASK_ALLOW_PAID_PROVIDERS": "false",
            "TINYFISH_STAGING_INTEGRATION": "0",
        })
        commands = [
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            [sys.executable, "-m", "alembic", "current"],
            [sys.executable, "-m", "ruff", "check", "app", "tests"],
            [sys.executable, "-m", "pytest", "-q", "-rs", "-W", "error", "--tb=line", "--show-capture=no", *sys.argv[1:]],
        ]
        print("Using disposable local QA database", flush=True)
        for args in commands:
            code = _run(args, env)
            if code:
                print(f"Check failed: {' '.join(args[2:])}", flush=True)
                return code
        return 0
    finally:
        if created:
            if not name.startswith("agro_qa_"):
                raise RuntimeError("Refusing to remove a non-QA database")
            with postgres.connect() as db:
                db.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name"),
                           {"name": name})
                db.execute(text(f'DROP DATABASE "{name}"'))
            print("Disposable QA database removed", flush=True)
        postgres.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (SQLAlchemyError, RuntimeError, ValueError, OSError) as exc:
        print(f"Isolated test setup failed ({type(exc).__name__}); check the local database service and private configuration.",
              file=sys.stderr)
        raise SystemExit(2) from None
