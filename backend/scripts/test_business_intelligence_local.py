"""Run BI checks against a disposable database on the documented local cluster."""
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import _make_engine
from scripts.test_research_reports_local import database_command


def main():
    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL or settings.DATABASE_URL)
    if settings.APP_ENV.lower() not in {"development", "test"} or any(
        u.host not in {"127.0.0.1", "localhost", "::1"} or u.port != 5439 for u in (runtime, admin)
    ):
        raise SystemExit("Refusing to use a database outside local development port 5439.")
    name = "agroverse_bi_test_" + uuid.uuid4().hex
    engine = _make_engine(admin.render_as_string(hide_password=False))
    created = False
    try:
        database_command(engine, f'CREATE DATABASE "{name}"')
        created = True
        with tempfile.TemporaryDirectory(prefix="agroverse-bi-") as storage:
            env = os.environ.copy()
            env.update(APP_ENV="test", DATABASE_URL=runtime.set(database=name).render_as_string(hide_password=False),
                       DATABASE_ADMIN_URL=admin.set(database=name).render_as_string(hide_password=False),
                       STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=storage, EMAIL_BACKEND="local_inbox",
                       ASK_ALLOW_PAID_PROVIDERS="false", AGROVERSE_DISABLE_OLLAMA="1",
                       ASK_OPTIONAL_INTEGRATIONS_ENABLED="false", ASK_EMBEDDING_PROVIDER="disabled",
                       AGROVERSE_SKIP_DEMO_SEED="1", MONITOR_SCHEDULER_ENABLED="false")
            cwd = Path(__file__).resolve().parents[1]
            for args in (["-m", "alembic", "upgrade", "head"],
                         ["-m", "pytest", "tests/test_business_intelligence.py", "-q", "-s"]):
                result = subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)
                print(" ".join(args[:3]), "passed" if result.returncode == 0 else "failed")
                output = result.stdout + result.stderr
                for url in (runtime, admin):
                    output = output.replace(url.render_as_string(hide_password=False), "[database]")
                    if url.password:
                        output = output.replace(url.password, "[redacted]")
                if result.returncode:
                    print(output[-9000:])
                    raise SystemExit(result.returncode)
                if "pytest" in args:
                    summary = re.search(r"\d+ passed[^\r\n]*", output)
                    if summary:
                        print(summary.group())
                    for line in output.splitlines():
                        if "BI_BENCH" in line:
                            print(line.lstrip("."))
    finally:
        if created:
            database_command(engine, f'DROP DATABASE "{name}" WITH (FORCE)')
        engine.dispose()


if __name__ == "__main__":
    main()
