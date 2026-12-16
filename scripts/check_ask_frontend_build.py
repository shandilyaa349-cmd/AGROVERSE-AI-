"""Build into a unique directory without replacing the running Next dev build."""
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path


def main():
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required")
    suffix = uuid.uuid4().hex
    build = frontend / (".next-ask-qa-" + suffix)
    config = frontend / ("tsconfig.ask-qa-" + suffix + ".json")
    next_env = frontend / "next-env.d.ts"
    previous_env = next_env.read_bytes() if next_env.exists() else None
    env = {**os.environ, "ASK_QA_BUILD_DIR": build.name, "ASK_QA_TSCONFIG": config.name,
           "NEXT_TELEMETRY_DISABLED": "1", "NEXT_PUBLIC_API_URL": "http://127.0.0.1:8001/api/v1"}
    try:
        config.write_text(json.dumps({"extends": "./tsconfig.json", "include": ["next-env.d.ts", "src/**/*.ts",
                         "src/**/*.tsx", build.name + "/types/**/*.ts"], "exclude": ["node_modules", ".next"]}))
        return subprocess.run([node, "node_modules/next/dist/bin/next", "build"], cwd=frontend,
                              env=env, check=False).returncode
    finally:
        if previous_env is not None:
            next_env.write_bytes(previous_env)
        config.unlink(missing_ok=True)
        if build.exists() and build.parent == frontend and build.name.startswith(".next-ask-qa-"):
            shutil.rmtree(build)


if __name__ == "__main__":
    raise SystemExit(main())
