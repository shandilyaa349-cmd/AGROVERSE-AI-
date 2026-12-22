"""Run browser acceptance against a disposable cluster and frontend copy on Windows."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
PG = Path(os.environ.get("PHASE4_POSTGRES_BIN", r"D:\pgsql16\bin"))
PY = ROOT / "backend/.venv/Scripts/python.exe"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    tmp_root = ROOT / "tmp"
    tmp_root.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="phase4-", dir=tmp_root)).resolve()
    pgdata = work / "pgdata"
    frontend = work / "frontend"
    junction = frontend / "node_modules"
    ports = set()
    while len(ports) < 3:
        ports.add(free_port())
    pgport, apiport, webport = sorted(ports)
    assert not ports.intersection({5432, 5439, 8001, 3001, 11434})
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "COMSPEC", "USERPROFILE", "LOCALAPPDATA") if k in os.environ}
    env.update({
        # Development retains rate limiting with its documented 5× local limits.
        # This browser run generates many rapid navigations from one IP.
        "APP_ENV": "development", "AGROVERSE_SKIP_DEMO_SEED": "1", "MONITOR_SCHEDULER_ENABLED": "false",
        "DATABASE_URL": f"postgresql+pg8000://phase4_runtime@127.0.0.1:{pgport}/phase4_test",
        "DATABASE_ADMIN_URL": f"postgresql+pg8000://phase4_admin@127.0.0.1:{pgport}/phase4_test",
        "PHASE4_PG_PORT": str(pgport), "PYTHONPATH": os.pathsep.join(map(str, [ROOT / 'tests/e2e/phase4_guard', ROOT / 'backend'])),
        "EMAIL_BACKEND": "disabled", "OUTREACH_DELIVERY_ENABLED": "false", "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_PATH": str(work / "storage"), "AI_PROVIDER": "deterministic", "AGROVERSE_AI_PROVIDER": "deterministic",
        "AGROVERSE_NATIVE_ENABLED": "0", "AGROVERSE_DISABLE_OLLAMA": "1", "ASK_EMBEDDING_PROVIDER": "disabled",
        "ASK_WORKER_POLL_SECONDS": "1",
        "ASK_ALLOW_PAID_PROVIDERS": "false", "ASK_PUBLIC_WEB_ENABLED": "false", "TINYFISH_ENABLED": "false",
        "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "ASK_MCP_CLIENT_ENABLED": "false", "ASK_MCP_SERVER_ENABLED": "false",
        "FRONTEND_URL": f"http://127.0.0.1:{webport}", "CORS_ORIGINS": f"http://127.0.0.1:{webport}",
        "NEXT_PUBLIC_API_URL": f"http://127.0.0.1:{apiport}/api/v1", "NEXT_TELEMETRY_DISABLED": "1",
        "PHASE4_WEB": f"http://127.0.0.1:{webport}", "PHASE4_API": f"http://127.0.0.1:{apiport}",
        "PHASE4_PASSWORD": secrets.token_urlsafe(24), "JWT_SECRET_KEY": secrets.token_urlsafe(48),
    })
    processes = []
    handles = []
    started = False

    def run(args, cwd=None):
        # PostgreSQL's Windows restricted-token re-exec can stall with pipe handles.
        with open(work / 'command.log', 'w', encoding='utf-8') as log:
            result = subprocess.run(list(map(str, args)), cwd=cwd or work, env=env,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            raise RuntimeError(f"{Path(args[0]).name} failed with exit {result.returncode}; inspect local configuration")

    def launch(args, cwd, name):
        log = open(work / (name + '.log'), 'w', encoding='utf-8')
        handles.append(log)
        p = subprocess.Popen(list(map(str, args)), cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        processes.append(p)

    try:
        run([PG / 'initdb.exe', '-D', pgdata, '-U', 'phase4_admin', '-A', 'trust', '-E', 'UTF8', '--no-locale', '--no-sync'])
        # Durability is unnecessary for this disposable cluster.
        run([PG / 'pg_ctl.exe', '-D', pgdata, '-l', work / 'postgres.log', '-o', f'-h 127.0.0.1 -p {pgport} -c fsync=off -c synchronous_commit=off', '-w', 'start'])
        started = True
        psql = [PG / 'psql.exe', '-h', '127.0.0.1', '-p', str(pgport), '-U', 'phase4_admin', '-v', 'ON_ERROR_STOP=1']
        run([*psql, '-d', 'postgres', '-c', 'CREATE ROLE phase4_runtime LOGIN NOSUPERUSER NOBYPASSRLS'])
        run([PG / 'createdb.exe', '-h', '127.0.0.1', '-p', str(pgport), '-U', 'phase4_admin', 'phase4_test'])
        run([PY, '-m', 'alembic', 'upgrade', 'head'], ROOT / 'backend')
        run([*psql, '-d', 'phase4_test', '-c', 'GRANT USAGE ON SCHEMA public TO phase4_runtime; GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO phase4_runtime; GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO phase4_runtime; GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO phase4_runtime;'])
        frontend.mkdir()
        for name in ('src', 'public'):
            shutil.copytree(ROOT / 'frontend' / name, frontend / name)
        for name in ('next.config.ts', 'postcss.config.mjs', 'tsconfig.json', 'package.json', 'next-env.d.ts'):
            shutil.copy2(ROOT / 'frontend' / name, frontend / name)
        # Use the already verified production build to avoid recompiling every
        # route on a memory-constrained Windows host. Keep it separate from the
        # developer's build directory. Browser requests to the build's loopback
        # API origin are explicitly redirected to the disposable API by Playwright.
        build = Path(os.environ.get('PHASE4_FRONTEND_BUILD', ROOT / 'frontend/.next')).resolve()
        if not (build / 'BUILD_ID').is_file():
            raise RuntimeError('Run the frontend production build before browser acceptance')
        shutil.copytree(build, frontend / '.next', ignore=shutil.ignore_patterns('cache', 'dev'))
        run(['cmd.exe', '/d', '/c', 'mklink', '/J', junction, ROOT / 'frontend/node_modules'])
        launch([PY, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(apiport), '--no-access-log'], work, 'api')
        launch([PY, '-m', 'app.ask_worker'], ROOT / 'backend', 'worker')
        launch(['node', 'node_modules/next/dist/bin/next', 'start', '--hostname', '127.0.0.1', '--port', str(webport)], frontend, 'web')
        for _ in range(120):
            if any(p.poll() is not None for p in processes):
                for name in ('api', 'web'):
                    tail = (work / (name + '.log')).read_text(encoding='utf-8', errors='replace')[-2500:]
                    print(name, tail.replace(env['PHASE4_PASSWORD'], '[redacted]').replace(env['JWT_SECRET_KEY'], '[redacted]'), flush=True)
                raise RuntimeError('An owned server exited during startup')
            try:
                urllib.request.urlopen(env['PHASE4_API'] + '/health', timeout=1).close()
                with socket.create_connection(('127.0.0.1', webport), timeout=1):
                    break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError('Owned servers did not become ready')
        body = json.dumps({'email': 'phase4-buyer@example.com', 'password': env['PHASE4_PASSWORD'],
                           'full_name': 'Synthetic Buyer', 'org_name': 'Synthetic Phase Four', 'org_type': 'buyer', 'country_code': 'IN'}).encode()
        req = urllib.request.Request(env['PHASE4_API'] + '/api/v1/auth/register', data=body, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=30) as response:
            response.read()
        print(f'Disposable PostgreSQL, API and frontend ready on ports {pgport}, {apiport}, {webport}', flush=True)
        return subprocess.call(['node', str(ROOT / 'tests/e2e/phase4-browser.cjs')], cwd=ROOT, env=env)
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True)
                p.wait(timeout=20)
        for h in handles:
            h.close()
        if started:
            subprocess.run([str(PG / 'pg_ctl.exe'), '-D', str(pgdata), '-m', 'fast', '-w', 'stop'], capture_output=True, check=True)
        # Never recurse through the dependency junction or outside the owned directory.
        if junction.exists():
            os.rmdir(junction)
        assert work.parent == tmp_root.resolve() and work.name.startswith('phase4-')
        shutil.rmtree(work)


if __name__ == '__main__':
    raise SystemExit(main())
