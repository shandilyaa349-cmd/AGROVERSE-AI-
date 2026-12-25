"""Start or wait for the existing local PostgreSQL cluster used by tests."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy.engine import make_url


def ensure_local_postgres(settings, timeout=600):
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV not in {"development", "test"} or any(
        url.host not in {"127.0.0.1", "localhost"} or url.port != 5439 for url in urls
    ):
        raise RuntimeError("Local PostgreSQL startup requires development or test URLs on loopback port 5439")

    root = Path(__file__).resolve().parents[1]
    pg_bin = Path(os.environ.get("AGROVERSE_PG_BIN", "D:/pgsql16/bin"))
    data = Path(os.environ.get("AGROVERSE_PG_DATA", str(root.parent / ".local-pgdata")))
    ctl, ready = pg_bin / "pg_ctl.exe", pg_bin / "pg_isready.exe"
    def is_ready():
        if not ready.is_file():
            try:
                with socket.create_connection(("127.0.0.1", 5439), timeout=2):
                    return True
            except OSError:
                return False
        return subprocess.run([str(ready), "-h", "127.0.0.1", "-p", "5439", "-t", "2"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0

    if is_ready():
        return
    if not ctl.is_file() or not ready.is_file() or not (data / "PG_VERSION").is_file():
        raise RuntimeError("Local PostgreSQL tools or data directory missing. Check AGROVERSE_PG_BIN and AGROVERSE_PG_DATA")
    status = subprocess.run([str(ctl), "-D", str(data), "status"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    if status.returncode != 0:
        log = root / "tmp" / "postgres-startup.log"
        log.parent.mkdir(exist_ok=True)
        print("Starting local PostgreSQL on port 5439. Recovery can take several minutes.", flush=True)
        started = subprocess.run([str(ctl), "-D", str(data), "-l", str(log), "-o", "-h 127.0.0.1 -p 5439",
                                  "-w", "-t", str(timeout), "start"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if started.returncode and not is_ready():
            status = subprocess.run([str(ctl), "-D", str(data), "status"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            if status.returncode:
                raise RuntimeError(f"Local PostgreSQL failed to start. Check {log}")
    deadline = time.monotonic() + timeout
    while not is_ready():
        if time.monotonic() >= deadline:
            raise RuntimeError("Local PostgreSQL is still unavailable on port 5439. Check tmp/postgres-startup.log")
        time.sleep(1)


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    from app.core.config import get_settings

    try:
        ensure_local_postgres(get_settings())
        print("Local PostgreSQL is ready on 127.0.0.1:5439.")
    except (RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None
