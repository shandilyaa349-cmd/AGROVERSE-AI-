"""Run ASK and security integration tests on a new Windows PostgreSQL cluster."""
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PG = Path(os.environ.get("PHASE5_POSTGRES_BIN", r"D:\pgsql16\bin"))
PY = ROOT / "backend/.venv/Scripts/python.exe"


def main():
    parent = (ROOT / "tmp").resolve()
    parent.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="phase5-security-", dir=parent)).resolve()
    data = work / "pgdata"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    if port in {5432, 5439, 8001, 3001, 11434}:
        raise RuntimeError("Refusing an application port")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA") if k in os.environ}
    env.update({
        "APP_ENV": "test", "DATABASE_URL": f"postgresql+pg8000://phase5_runtime@127.0.0.1:{port}/phase5_test",
        "DATABASE_ADMIN_URL": f"postgresql+pg8000://phase5_admin@127.0.0.1:{port}/phase5_test",
        "PHASE4_PG_PORT": str(port), "PYTHONPATH": os.pathsep.join(map(str, [ROOT / "tests/e2e/phase4_guard", ROOT / "backend"])),
        "AGROVERSE_SKIP_DEMO_SEED": "1", "MONITOR_SCHEDULER_ENABLED": "false", "EMAIL_BACKEND": "local_inbox",
        "LOCAL_EMAIL_INBOX_PATH": str(work / "synthetic-inbox"), "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_PATH": str(work / "storage"), "OUTREACH_DELIVERY_ENABLED": "false",
        "ASK_ALLOW_PAID_PROVIDERS": "false", "ASK_PUBLIC_WEB_ENABLED": "false", "TINYFISH_ENABLED": "false",
        "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "ASK_MCP_CLIENT_ENABLED": "false", "ASK_MCP_SERVER_ENABLED": "false",
        "ASK_EMBEDDING_PROVIDER": "disabled", "AGROVERSE_DISABLE_OLLAMA": "1", "AGROVERSE_NATIVE_ENABLED": "0",
        "JWT_SECRET_KEY": secrets.token_urlsafe(48), "DEMO_SEED_PASSWORD": secrets.token_urlsafe(24),
    })
    started = False

    def run(args, cwd=None):
        with (work / "command.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(list(map(str, args)), cwd=cwd or work, env=env, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            raise RuntimeError(f"{Path(args[0]).name} exited {result.returncode}")

    try:
        run([PG / "initdb.exe", "-D", data, "-U", "phase5_admin", "-A", "trust", "-E", "UTF8", "--no-locale", "--no-sync"])
        run([PG / "pg_ctl.exe", "-D", data, "-l", work / "postgres.log", "-o",
             f"-h 127.0.0.1 -p {port} -c fsync=off -c synchronous_commit=off", "-w", "start"])
        started = True
        psql = [PG / "psql.exe", "-h", "127.0.0.1", "-p", str(port), "-U", "phase5_admin", "-v", "ON_ERROR_STOP=1"]
        run([*psql, "-d", "postgres", "-c", "CREATE ROLE phase5_runtime LOGIN NOSUPERUSER NOBYPASSRLS"])
        run([PG / "createdb.exe", "-h", "127.0.0.1", "-p", str(port), "-U", "phase5_admin", "phase5_test"])
        run([PY, "-m", "alembic", "upgrade", "head"], ROOT / "backend")
        run([*psql, "-d", "phase5_test", "-c", "GRANT USAGE ON SCHEMA public TO phase5_runtime; "
             "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO phase5_runtime; "
             "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO phase5_runtime; "
             "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO phase5_runtime;"])
        run([PY, "-c", "from app.core.database import AdminSessionLocal; "
             "from app.services.seed import seed_demo_data; "
             "db = AdminSessionLocal(); seed_demo_data(db); db.close()"], ROOT / "backend")
        print("Disposable PostgreSQL migrated. Running synthetic ASK and security tests.", flush=True)
        return subprocess.call([str(PY), "-m", "pytest", "-q", "--tb=no", "tests/test_ask_api.py",
                                "tests/test_security_integration.py",
                                "tests/test_ask_security.py::test_ask_api_rls_sse_dataset_vault_and_integration_isolation"],
                               cwd=ROOT / "backend", env=env)
    finally:
        if started:
            subprocess.run([str(PG / "pg_ctl.exe"), "-D", str(data), "-m", "fast", "-w", "stop"],
                           capture_output=True, check=True)
        assert work.parent == parent and work.name.startswith("phase5-security-")
        shutil.rmtree(work)


if __name__ == "__main__":
    raise SystemExit(main())
