"""Disposable PostgreSQL database for direct local pytest runs."""

import os
import re
import secrets
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@contextmanager
def local_test_database():
    from app.core.config import get_settings

    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL)
    hosts = {"127.0.0.1", "localhost", "::1"}
    # Dedicated integration scripts already provision their own test clusters.
    if (settings.APP_ENV == "test" and runtime.host in hosts and admin.host in hosts
            and runtime.database == admin.database
            and (re.fullmatch(r"agro_qa_[0-9a-f]{12}", runtime.database or "")
                 or (runtime.port == admin.port and runtime.port != 5439))):
        yield
        return
    if os.environ.get("PHASE4_DISPOSABLE_PGVECTOR_URL"):
        yield
        return
    if (settings.APP_ENV not in {"development", "test"}
            or any(url.host not in hosts or url.port != 5439
                   or url.drivername != "postgresql+pg8000" for url in (runtime, admin))
            or not runtime.database or runtime.database != admin.database
            or not re.fullmatch(r"[a-z_][a-z0-9_]*", runtime.username or "")):
        raise RuntimeError("Local pytest requires a loopback PostgreSQL configuration on port 5439")

    from local_postgres import ensure_local_postgres

    ensure_local_postgres(settings)

    name = "agro_qa_" + uuid.uuid4().hex[:12]
    postgres = create_engine(admin.set(database="postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True,
                             connect_args={"ssl_context": False})
    changes = {
        "APP_ENV": "test",
        "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
        "DATABASE_ADMIN_URL": admin.set(database=name).render_as_string(hide_password=False),
        "DEMO_SEED_PASSWORD": secrets.token_urlsafe(32),
        "RUN_LISTING_DB_TESTS": "1",
        "ASK_ALLOW_PAID_PROVIDERS": "false",
        "TINYFISH_STAGING_INTEGRATION": "0",
    }
    old = {key: os.environ.get(key) for key in changes}
    created = False
    try:
        with postgres.connect() as db:
            db.execute(text(f'CREATE DATABASE "{name}"'))
            created = True
            db.execute(text(f'GRANT ALL PRIVILEGES ON DATABASE "{name}" TO "{runtime.username}"'))
        qa = create_engine(admin.set(database=name), isolation_level="AUTOCOMMIT", hide_parameters=True,
                           connect_args={"ssl_context": False})
        try:
            with qa.connect() as db:
                db.execute(text(f'GRANT USAGE, CREATE ON SCHEMA public TO "{runtime.username}"'))
        finally:
            qa.dispose()
        os.environ.update(changes)
        get_settings.cache_clear()
        result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                cwd=Path(__file__).resolve().parent, capture_output=True, check=False)
        if result.returncode:
            raise RuntimeError("Disposable database migration failed; run the isolated backend script for diagnostics")
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_settings.cache_clear()
        if created:
            with postgres.connect() as db:
                db.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                                "WHERE datname = :name AND pid <> pg_backend_pid()"), {"name": name})
                db.execute(text(f'DROP DATABASE "{name}"'))
        postgres.dispose()
