"""Test dump and restore using only disposable loopback QA databases."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from app.core.config import get_settings

    settings = get_settings()
    url = make_url(settings.DATABASE_ADMIN_URL)
    if (settings.APP_ENV != "test" or url.host not in {"localhost", "127.0.0.1", "::1"}
            or not re.fullmatch(r"agro_qa_[0-9a-f]{32}", url.database or "")):
        raise RuntimeError("A disposable loopback QA database is required")
    binaries = os.environ.get("PG_BIN", "")
    dump = str(Path(binaries) / "pg_dump") if binaries else shutil.which("pg_dump")
    restore = str(Path(binaries) / "pg_restore") if binaries else shutil.which("pg_restore")
    psql = str(Path(binaries) / "psql") if binaries else shutil.which("psql")
    if not dump or not restore or not psql:
        raise RuntimeError("Set PG_BIN to the local PostgreSQL binary directory")
    target = "agro_qa_" + uuid.uuid4().hex
    control = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    source = create_engine(url)
    created = False
    env = {**os.environ, "PGPASSWORD": url.password or "", "PGSSLMODE": "disable"}
    common = ["--host", url.host, "--port", str(url.port or 5432), "--username", url.username or ""]
    try:
        with source.begin() as conn:
            server_major = conn.dialect.server_version_info[0]
            conn.execute(text("CREATE TABLE qa_backup_probe (value text NOT NULL)"))
            conn.execute(text("INSERT INTO qa_backup_probe VALUES ('synthetic restore probe')"))
        with control.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{target}"'))
        created = True
        with tempfile.TemporaryDirectory(prefix="agro-backup-check-") as temp:
            archive = str(Path(temp) / "qa.dump")
            def run(command):
                result = subprocess.run(command, env=env, capture_output=True, check=False)
                if result.returncode:
                    details = [line for line in result.stderr.decode(errors="replace").splitlines()
                               if "error:" in line.lower() or "ERROR:" in line]
                    message = " | ".join(details[:4])
                    if url.password:
                        message = message.replace(url.password, "[redacted]")
                    raise RuntimeError(f"Local {Path(command[0]).name} failed with exit {result.returncode}: {message}")

            run([dump, *common, "--dbname", url.database, "--format=custom", "--file", archive])
            if server_major < 17:
                # PostgreSQL 17 restore emits a setting unavailable on older local servers.
                sql_file = Path(temp) / "restore.sql"
                run([restore, "--no-owner", "--no-privileges", "--file", str(sql_file), archive])
                with (
                    tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".sql", dir=temp, delete=False) as filtered,
                    sql_file.open(encoding="utf-8") as original,
                ):
                    for line in original:
                        if line.strip() != "SET transaction_timeout = 0;":
                            filtered.write(line)
                run([psql, *common, "--dbname", target, "-X", "-v", "ON_ERROR_STOP=1", "-f", filtered.name])
            else:
                run([restore, *common, "--dbname", target, "--no-owner", "--no-privileges", "--exit-on-error", archive])
        restored = create_engine(url.set(database=target))
        try:
            with restored.connect() as conn:
                if conn.scalar(text("SELECT value FROM qa_backup_probe")) != "synthetic restore probe":
                    raise RuntimeError("Restored synthetic probe did not match")
                if not conn.scalar(text("SELECT version_num FROM alembic_version")):
                    raise RuntimeError("Restored migration revision is missing")
        finally:
            restored.dispose()
        print("PASS local QA dump and restore, synthetic data and migration revision", flush=True)
    finally:
        source.dispose()
        if created:
            with control.connect() as conn:
                conn.execute(text(f'DROP DATABASE "{target}" WITH (FORCE)'))
        control.dispose()


if __name__ == "__main__":
    main()
