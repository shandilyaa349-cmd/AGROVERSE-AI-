import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const python = process.platform === "win32"
  ? "backend/.venv/Scripts/python.exe" : "backend/.venv/bin/python";
const args = process.argv.slice(2);

function run(command, parameters, options = {}) {
  const result = spawnSync(command, parameters, { cwd: root, stdio: "inherit", ...options });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

if (args.includes("--list")) {
  run(process.execPath, ["node_modules/@playwright/test/cli.js", "test", ...args], {
    cwd: root + "tests/e2e",
    env: { ...process.env, E2E_DEMO_PASSWORD: "collection-only" },
  });
} else {
  run(python, ["backend/local_postgres.py"]);
  // Next inlines public variables at build time. Keep the normal build intact.
  const env = { ...process.env, ASK_QA_BUILD_DIR: ".next-e2e", ASK_QA_TSCONFIG: "tsconfig.e2e.json",
    NEXT_PUBLIC_API_URL: "http://127.0.0.1:8003/api/v1" };
  run(process.execPath, ["node_modules/next/dist/bin/next", "build"], {
    cwd: root + "frontend", env,
  });
  run(root + python, ["../scripts/run_isolated_qa.py", "../scripts/run_release_acceptance.py", ...args],
    { cwd: root + "backend", env });
}
