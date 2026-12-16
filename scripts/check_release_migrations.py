"""Round-trip the latest migration only on a disposable local QA database."""

import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from app.core.config import get_settings

    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV != "test" or any(
        url.host not in {"localhost", "127.0.0.1", "::1"}
        or not (url.database or "").startswith("agro_qa_") for url in urls
    ):
        raise RuntimeError("A disposable loopback QA database is required")
    for args in (["downgrade", "-1"], ["upgrade", "head"]):
        result = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT / "backend", check=False,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise RuntimeError("Local migration step failed: " + " ".join(args))
        print("PASS migration", *args, flush=True)
    engine = create_engine(settings.DATABASE_URL)
    try:
        with engine.connect() as conn:
            role = conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
            if role.rolsuper or role.rolbypassrls:
                raise RuntimeError("Runtime role has elevated PostgreSQL privileges")
            print("PASS runtime role is non-superuser and NOBYPASSRLS", flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
