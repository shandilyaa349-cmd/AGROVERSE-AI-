"""Bundle the built Vinext staging Worker locally without contacting Cloudflare."""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERN = re.compile(
    rb"\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    rb"|AKIA[0-9A-Z]{16}|re_[A-Za-z0-9_]{20,}|gsk_[A-Za-z0-9]{40,}|whsec_[A-Za-z0-9+/=]{16,})\b"
    rb"|-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"
)

if __name__ == "__main__":
    wrangler = os.environ.get("WRANGLER_JS", "")
    if not Path(wrangler).is_file():
        raise SystemExit("Set WRANGLER_JS to the pinned local Wrangler JavaScript entrypoint")
    frontend = Path(os.environ.get("FRONTEND_BUILD_ROOT", ROOT / "frontend")).resolve()
    if not (frontend / ".cloudflare/output/v1/workers/default/bundle/index.js").is_file():
        raise SystemExit("Build Vinext staging output before running the frontend dry run")
    output = frontend / ".cloudflare/output/v1/workers/default"
    for path in output.rglob("*"):
        if path.is_file() and SECRET_PATTERN.search(path.read_bytes()):
            raise SystemExit(f"Potential secret in frontend build artifact {path.relative_to(output)}")
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "CI": "true"}
    for key in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_KEY", "CLOUDFLARE_EMAIL"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="agro-web-check-") as temporary:
        subprocess.run([shutil.which("node") or "node", wrangler, "deploy", "--dry-run", "--config",
                        "wrangler.staging.jsonc", "--outdir", temporary], cwd=frontend, env=env,
                       check=True, timeout=180)
