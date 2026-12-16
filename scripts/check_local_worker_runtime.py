"""Smoke-test the Python Worker locally against a disposable QA database."""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def link_or_copy(src, dest):
    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)
    return dest


def main():
    from app.core.config import get_settings

    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV != "test" or any(
        url.host not in {"localhost", "127.0.0.1", "::1"}
        or not (url.database or "").startswith("agro_qa_") for url in urls
    ):
        raise RuntimeError("Run through run_isolated_qa.py with loopback QA databases")
    wrangler = os.environ.get("WRANGLER_JS", "")
    if not Path(wrangler).is_file():
        raise RuntimeError("Set WRANGLER_JS to the local Wrangler entrypoint")
    source = ROOT / "backend"
    with tempfile.TemporaryDirectory(prefix=".worker-build-", dir=source) as temporary:
        stage = Path(temporary)
        from prepare_staging_worker import prepare

        prepare(stage, copy_function=link_or_copy)
        config = json.loads((source / "wrangler.staging.jsonc").read_text(encoding="utf-8"))
        config["vars"]["FRONTEND_URL"] = "https://staging.agroverse.test"
        config["vars"]["CORS_ORIGINS"] = "https://staging.agroverse.test"
        (stage / "wrangler.jsonc").write_text(json.dumps(config), encoding="utf-8")
        (stage / ".dev.vars").write_text(
            f"JWT_SECRET_KEY={secrets.token_urlsafe(40)}\nVAULT_MASTER_KEY={secrets.token_urlsafe(40)}\n"
            "TURNSTILE_SITE_KEY=local-test\nTURNSTILE_SECRET_KEY=local-test\n", encoding="utf-8"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLOUDFLARE_", "CF_"))}
        env.update({"WRANGLER_SEND_METRICS": "false", "WRANGLER_HIDE_BANNER": "true", "CI": "true"})
        for binding, url in zip(("HYPERDRIVE", "HYPERDRIVE_ADMIN"), urls, strict=True):
            env[f"CLOUDFLARE_HYPERDRIVE_LOCAL_CONNECTION_STRING_{binding}"] = url.set(
                drivername="postgresql"
            ).render_as_string(hide_password=False)
        port, inspector = free_port(), free_port()
        command = [shutil.which("node") or "node", wrangler, "dev", "--local", "--ip", "127.0.0.1",
                   "--port", str(port), "--inspector-port", str(inspector), "--config", "wrangler.jsonc",
                   "--show-interactive-dev-session=false"]
        passed = False
        with (stage / "worker.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=stage, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                base = f"http://127.0.0.1:{port}"
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("Local Worker exited before becoming ready")
                    try:
                        with opener.open(base + "/health", timeout=3) as response:
                            if response.status == 200:
                                break
                    except urllib.error.HTTPError as exc:
                        raise RuntimeError(f"Local Worker health returned HTTP {exc.code}") from None
                    except (OSError, urllib.error.URLError):
                        time.sleep(1)
                else:
                    raise RuntimeError("Local Worker health timed out")
                for route in ("/health", "/ready", "/api/v1/categories"):
                    with opener.open(base + route, timeout=30) as response:
                        if response.status != 200:
                            raise RuntimeError(f"Local Worker {route} returned {response.status}")
                    print("PASS local Worker", route, flush=True)
                passed = True
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False, capture_output=True)
                    else:
                        process.terminate()
                    process.wait(timeout=15)
                log.flush()
                if not passed:
                    # Report only exception names and module names from the private log.
                    content = (stage / "worker.log").read_text(encoding="utf-8", errors="replace")
                    errors = sorted(set(re.findall(
                        r"\b(?:ModuleNotFoundError|ImportError|RuntimeError|NotImplementedError|"
                        r"OSError|TypeError|AttributeError|OperationalError|Error)\b", content
                    )))
                    print("Local Worker error types", ", ".join(errors) or "none recorded", flush=True)
                    indicators = {
                        "unknown CLI argument": r"unknown argument|unrecognized (?:argument|option)",
                        "invalid configuration": r"invalid (?:configuration|config|binding|value)",
                        "missing Python package": r"ModuleNotFoundError|No module named",
                        "unsupported runtime operation": r"NotImplementedError|not supported|not implemented",
                        "runtime initialization failed": r"failed to (?:initialize|start|load)|initialization failed",
                        "connection failure": r"connection (?:refused|failed|closed)|ECONNREFUSED",
                        "permission failure": r"permission denied|access is denied|EACCES",
                    }
                    print("Local Worker diagnostics", ", ".join(
                        label for label, pattern in indicators.items() if re.search(pattern, content, re.IGNORECASE)
                    ) or "unclassified", flush=True)
                    details = re.findall(r"ModuleNotFoundError: No module named '[\w.]+'", content)
                    print("Local Worker Python diagnostics", sorted(set(details))[:5], flush=True)


if __name__ == "__main__":
    main()
