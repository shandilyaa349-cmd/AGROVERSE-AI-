"""Run the synthetic PWA smoke test against an owned local Next server."""

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 3028))
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node is required")
    env = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1", "PWA_TEST_URL": "http://127.0.0.1:3028",
           "PWA_ARTIFACT_DIR": os.environ.get("PWA_ARTIFACT_DIR", str(ROOT / "artifacts" / "release-qa-mobile"))}
    server = subprocess.Popen([node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3028"],
                              cwd=ROOT / "frontend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(90):
            if server.poll() is not None:
                raise RuntimeError("Local Next server exited")
            try:
                with urllib.request.urlopen(env["PWA_TEST_URL"], timeout=2):
                    break
            except (OSError, urllib.error.URLError):
                time.sleep(1)
        else:
            raise RuntimeError("Local Next server did not become ready")
        return subprocess.run([node, "tests/e2e/mobile-pwa-smoke.cjs"], cwd=ROOT, env=env, check=False).returncode
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    sys.exit(main())
