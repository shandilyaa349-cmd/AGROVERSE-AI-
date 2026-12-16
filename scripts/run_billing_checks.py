"""Run billing checks on a disposable local PostgreSQL database only."""
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import get_settings  # noqa: E402


def main():
    settings = get_settings()
    admin, runtime = map(make_url, (settings.DATABASE_ADMIN_URL, settings.DATABASE_URL))
    for url in (admin, runtime):
        if url.host not in {"localhost", "127.0.0.1"} or url.port != 5439:
            raise SystemExit("Refusing a database outside the local test port.")
    name = "agroverse_billing_test_" + secrets.token_hex(8)
    control = create_engine(admin.set(database="postgres"), isolation_level="AUTOCOMMIT")
    created = False
    with tempfile.TemporaryDirectory(prefix="agroverse-billing-") as storage:
        env = {**os.environ, "APP_ENV": "test", "AGROVERSE_SKIP_DEMO_SEED": "1",
               "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
               "DATABASE_ADMIN_URL": admin.set(database=name).render_as_string(hide_password=False),
               "DEMO_SEED_PASSWORD": secrets.token_urlsafe(24), "STORAGE_BACKEND": "local",
               "LOCAL_STORAGE_PATH": storage, "EMAIL_BACKEND": "local_inbox",
               "MONITOR_SCHEDULER_ENABLED": "false"}
        if "--trade-operations" in sys.argv:
            env.update({"ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "ASK_ALLOW_PAID_PROVIDERS": "false",
                        "TINYFISH_ENABLED": "false"})

        def run(args):
            result = subprocess.run([sys.executable, *args], cwd=ROOT / "backend", env=env,
                                    text=True, capture_output=True)
            if result.returncode:
                output = result.stdout + result.stderr
                for secret in (admin.password, runtime.password, env["DEMO_SEED_PASSWORD"],
                               env["DATABASE_URL"], env["DATABASE_ADMIN_URL"]):
                    if secret:
                        output = output.replace(str(secret), "[redacted]")
                output = re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[redacted]", output)
                print(output[-8000:])
                raise SystemExit(result.returncode)
            print("Passed:", " ".join(args[:3]))

        try:
            with control.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{name}"'))
            created = True
            run(["-m", "alembic", "upgrade", "head"])
            run(["-c", "from app.core.database import AdminSessionLocal; from app.services.seed import seed_demo_data; "
                 "db=AdminSessionLocal(); seed_demo_data(db); db.close()"])
            if "--migration-roundtrip" in sys.argv:
                run(["-m", "alembic", "downgrade", "-1"])
                run(["-m", "alembic", "upgrade", "head"])
            if "--migration-only" in sys.argv:
                return
            if "--trade-operations" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_trade_operations.py", "tests/test_scheduler_tick.py"])
                return
            if "--localization" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_localization.py"])
                return
            if "--sourcing" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_sourcing.py", "tests/test_scheduler_tick.py"])
                return
            if "--enterprise" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_enterprise_workspace.py", "tests/test_workspace_oidc.py", "tests/test_workspace_policy.py", "tests/test_billing_workspace.py",
                     "tests/test_ask_api.py", "tests/test_support_workspace.py"])
                return
            if "--enterprise-only" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_enterprise_workspace.py", "tests/test_workspace_oidc.py", "tests/test_workspace_policy.py"])
                return
            if "--regression-only" in sys.argv:
                run(["-m", "pytest", "-q", "tests/test_ask_api.py", "tests/test_support_workspace.py"])
                return
            run(["-m", "pytest", "-q", "tests/test_billing_workspace.py"])
        finally:
            if created:
                with control.connect() as conn:
                    conn.execute(text(f'DROP DATABASE "{name}"'))
            control.dispose()


if __name__ == "__main__":
    main()


