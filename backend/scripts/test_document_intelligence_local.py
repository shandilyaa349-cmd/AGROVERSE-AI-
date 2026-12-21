"""Run document tests on a disposable loopback PostgreSQL database."""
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
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL or settings.DATABASE_URL)]
    if settings.APP_ENV.lower() not in {"development", "test"} or any(
        url.host not in {"127.0.0.1", "localhost", "::1"} or url.port != 5439 for url in urls
    ):
        raise SystemExit("Refusing to run outside the local development database on port 5439.")
    name = "agroverse_document_test_" + uuid.uuid4().hex
    engine = _make_engine(urls[1].render_as_string(hide_password=False))
    created = False
    storage = tempfile.TemporaryDirectory(prefix="agroverse-doc-test-")
    try:
        database_command(engine, f'CREATE DATABASE "{name}"')
        created = True
        env = os.environ.copy()
        env.update(APP_ENV="test", DATABASE_URL=urls[0].set(database=name).render_as_string(hide_password=False),
                   DATABASE_ADMIN_URL=urls[1].set(database=name).render_as_string(hide_password=False),
                   STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=storage.name, EMAIL_BACKEND="local_inbox",
                   ASK_EMBEDDING_PROVIDER="disabled", ASK_ALLOW_PAID_PROVIDERS="false",
                   ASK_OPTIONAL_INTEGRATIONS_ENABLED="false", AGROVERSE_DISABLE_OLLAMA="1")
        cwd = Path(__file__).resolve().parents[1]
        for args in (["-m", "alembic", "upgrade", "head"],
                     ["-m", "pytest", "tests/test_document_intelligence.py", "tests/test_admin_database_health.py", "-q"]):
            result = subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)
            print(" ".join(args[:3]), "passed" if result.returncode == 0 else "failed")
            if not result.returncode and "pytest" in args:
                print(result.stdout.strip().splitlines()[-1])
            if result.returncode:
                output = result.stdout + result.stderr
                for url in urls:
                    output = output.replace(url.render_as_string(hide_password=False), "[database]")
                    if url.password:
                        output = output.replace(url.password, "[redacted]")
                print(output[-6000:])
                raise SystemExit(result.returncode)
    finally:
        if created and re.fullmatch(r"agroverse_document_test_[0-9a-f]{32}", name):
            database_command(engine, f'DROP DATABASE "{name}" WITH (FORCE)')
        engine.dispose()
        storage.cleanup()


if __name__ == "__main__":
    main()
