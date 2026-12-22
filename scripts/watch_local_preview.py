"""Supervise the existing isolated Windows preview. No tunnels or deployments."""
import argparse
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACK = ROOT / "backend"
FRONT = ROOT / "frontend"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def healthy(url):
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path,
                        help="Existing isolated preview directory under the repository's tmp folder")
    parser.add_argument("--pg-bin", type=Path, default=Path("D:/pgsql16/bin"))
    args = parser.parse_args()
    state = args.state_dir.resolve()
    if not state.is_relative_to((ROOT / "tmp").resolve()):
        raise SystemExit("State directory must be inside the repository's tmp folder.")
    if not (state / "pgdata/PG_VERSION").is_file() or not (state / "runtime-secrets.json").is_file():
        raise SystemExit("Existing isolated preview database and configuration are required.")
    if any(listening(port) for port in (3100, 8100)):
        raise SystemExit("Preview ports are occupied. No processes were changed.")
    node = shutil.which("node")
    python = BACK / ".venv/Scripts/python.exe"
    if not node or not python.is_file() or not (FRONT / ".next/BUILD_ID").is_file():
        raise SystemExit("Node, the backend virtual environment and a frontend build are required.")

    cfg = json.loads((state / "runtime-secrets.json").read_text(encoding="utf-8"))
    # Do not inherit provider credentials or production configuration.
    base = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
        "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "SYSTEMDRIVE"}}
    base.update(PYTHONPATH=str(BACK), PYTHONUTF8="1")
    env = dict(base, APP_ENV="development", DEBUG="false",
               DATABASE_URL=f"postgresql+pg8000://agroverse:{cfg['app']}@127.0.0.1:55439/agroverse_free_stage",
               DATABASE_ADMIN_URL=f"postgresql+pg8000://agro_admin:{cfg['admin']}@127.0.0.1:55439/agroverse_free_stage",
               JWT_SECRET_KEY=cfg["jwt"], VAULT_MASTER_KEY=cfg["vault"],
               FRONTEND_URL="http://127.0.0.1:3100", CORS_ORIGINS="http://127.0.0.1:3100",
               STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=str(state / "files"),
               EMAIL_BACKEND="disabled", OUTREACH_DELIVERY_ENABLED="false",
               AI_PROVIDER="deterministic", ASK_ALLOW_PAID_PROVIDERS="false",
               ASK_PUBLIC_WEB_ENABLED="true", TINYFISH_ENABLED="false",
               ASK_OPTIONAL_INTEGRATIONS_ENABLED="false", MONITOR_SCHEDULER_ENABLED="false",
               AGROVERSE_SKIP_DEMO_SEED="1", AI_ALLOW_DETERMINISTIC_FALLBACK="true",
               LOCAL_RESEARCH_TEST_ALLOWANCE="100", BILLING_SIMULATION_ENABLED="false",
               ASK_WORKER_POLL_SECONDS="5")
    webenv = dict(base, NODE_ENV="production", NEXT_PUBLIC_API_URL="/api/v1",
                  AGROVERSE_LOCAL_PREVIEW_PROXY="true", LOCAL_API_PROXY_TARGET="http://127.0.0.1:8100")
    pgctl = str(args.pg_bin / "pg_ctl.exe")

    def pg(*arguments):
        return subprocess.run([pgctl, "-D", str(state / "pgdata"), *arguments], env=base,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=FLAGS).returncode

    started_pg = False
    children = {}

    def ensure_database():
        nonlocal started_pg
        if listening(55439):
            if pg("status") != 0:
                raise RuntimeError("Database port belongs to another instance.")
            return
        if pg("status") == 0:
            raise RuntimeError("Preview database is running on an unexpected port.")
        if pg("-l", str(state / "postgres-watch.log"), "-o", "-h 127.0.0.1 -p 55439", "-w", "start") != 0:
            raise RuntimeError("Could not start the isolated preview database.")
        started_pg = True

    services = {
        "api": ([python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8100", "--no-access-log"], env, BACK, "http://127.0.0.1:8100/ready", 8100),
        "worker": ([python, "-m", "app.ask_worker"], env, BACK, None, None),
        "web": ([node, FRONT / "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "--port", "3100"], webenv, FRONT, "http://127.0.0.1:3100/api/v1/health", 3100),
    }

    def start(name):
        command, process_env, cwd, _, port = services[name]
        if port and listening(port):
            raise RuntimeError(f"Port {port} is occupied; refusing to replace its process.")
        with (state / f"watch-{name}.log").open("ab", buffering=0) as log:
            children[name] = subprocess.Popen([str(x) for x in command], cwd=cwd, env=process_env,
                                              stdout=log, stderr=subprocess.STDOUT, creationflags=FLAGS)
        print(f"Started {name}", flush=True)

    def stop(name):
        process = children.pop(name, None)
        if process and process.poll() is None:
            # Windows virtual environments can launch a child interpreter.
            # Stop the owned process tree so its listener is released as well.
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FLAGS)
            else:
                process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            port = services[name][4]
            if port:
                for _ in range(20):
                    if not listening(port):
                        break
                    time.sleep(0.25)

    try:
        ensure_database()
        for name in services:
            start(name)
        failures = dict.fromkeys(services, 0)
        next_restart = dict.fromkeys(services, time.monotonic() + 30)
        print("Watching local preview at http://127.0.0.1:3100", flush=True)
        while True:
            time.sleep(10)
            try:
                ensure_database()
            except RuntimeError as error:
                print(str(error), flush=True)
                continue
            for name, (_, _, _, url, _) in services.items():
                process = children.get(name)
                ok = process is not None and process.poll() is None and (not url or healthy(url))
                failures[name] = 0 if ok else failures[name] + 1
                if failures[name] >= 3 and time.monotonic() >= next_restart[name]:
                    stop(name)
                    try:
                        start(name)
                    except RuntimeError as error:
                        print(str(error), flush=True)
                    next_restart[name] = time.monotonic() + 30
                    failures[name] = 0
    except KeyboardInterrupt:
        pass
    finally:
        for name in reversed(services):
            stop(name)
        if started_pg:
            pg("-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
