"""Run report tests in a disposable loopback-only PostgreSQL database."""
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import _make_engine


def database_command(engine, statement):
    # pg8000 needs DBAPI autocommit for CREATE/DROP DATABASE.
    conn = engine.raw_connection()
    try:
        conn.driver_connection.autocommit = True
        cursor = conn.cursor()
        try:
            cursor.execute(statement)
        finally:
            cursor.close()
    finally:
        conn.close()


def drop_test_database(engine, name):
    if not re.fullmatch(r"agroverse_report_test_[0-9a-f]{32}", name):
        raise ValueError("Invalid scratch database name")
    database_command(engine, f'DROP DATABASE "{name}" WITH (FORCE)')


def main():
    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL or settings.DATABASE_URL)
    if settings.APP_ENV.lower() not in {"development", "test"} or any(
        u.host not in {"127.0.0.1", "localhost", "::1"} or u.port != 5439 for u in (runtime, admin)
    ):
        raise SystemExit("Refusing to run outside the documented local PostgreSQL instance on port 5439.")
    name = "agroverse_report_test_" + uuid.uuid4().hex
    engine = _make_engine(admin.render_as_string(hide_password=False))
    created = False
    try:
        database_command(engine, f'CREATE DATABASE "{name}"')
        created = True
        env = os.environ.copy()
        env.update(APP_ENV="test", DATABASE_URL=runtime.set(database=name).render_as_string(hide_password=False),
                   DATABASE_ADMIN_URL=admin.set(database=name).render_as_string(hide_password=False))
        cwd = Path(__file__).resolve().parents[1]
        for args in (["-m", "alembic", "upgrade", "head"],
                     ["-m", "pytest", "tests/test_research_reports.py", "-q"]):
            result = subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)
            print(" ".join(args[:3]), "passed" if result.returncode == 0 else "failed")
            if result.returncode:
                output = result.stdout + result.stderr
                for url in (runtime, admin):
                    output = output.replace(url.render_as_string(hide_password=False), "[database]")
                    if url.password:
                        output = output.replace(url.password, "[redacted]")
                output = re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[token]", output)
                print(output[-6000:])
                raise SystemExit(result.returncode)
    finally:
        if created:
            drop_test_database(engine, name)
        engine.dispose()


if __name__ == "__main__":
    main()
