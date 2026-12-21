import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import path from "node:path";
import assert from "node:assert/strict";

const root = path.resolve(import.meta.dirname, "..");
const require = createRequire(path.join(root, "tests/e2e/package.json"));
const { chromium } = require("playwright");
const build = process.env.ASK_QA_BUILD_DIR || ".next-perf-round2";
if (!/^\.next-[a-zA-Z0-9-]+$/.test(build)) throw new Error("Invalid local build directory.");
const origin = "http://127.0.0.1:3056";
const server = spawn(process.execPath, [path.join(root, "frontend/node_modules/next/dist/bin/next"), "start", "-p", "3056"], {
  cwd: path.join(root, "frontend"), stdio: "ignore",
  env: { ...process.env, ASK_QA_BUILD_DIR: build, NEXT_PUBLIC_API_URL: "http://127.0.0.1:8001/api/v1" },
});
let browser;
try {
  let ready = false;
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(origin + "/products")).ok) { ready = true; break; } } catch { /* starting */ }
    if (server.exitCode !== null) break;
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  if (!ready) throw new Error("Local Next server did not start.");
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage();
  const requests = [];
  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v1/products") requests.push(url.search);
    await route.fulfill({ status: 200, json: { items: [], total: 0 }, headers: {
      "access-control-allow-origin": "*", "access-control-allow-methods": "GET,OPTIONS",
      "access-control-allow-headers": "content-type,x-request-id,accept-language",
    } });
  });
  await page.goto(origin + "/products");
  await page.waitForTimeout(1200);
  const first = requests[0];
  assert.ok(first, "Expected a public product request.");
  await page.locator('a[href="/"]:visible').first().click();
  await page.waitForURL(origin + "/");
  await page.locator('a[href="/products"]:visible').first().click();
  await page.waitForURL(origin + "/products");
  await page.waitForTimeout(1200);
  const count = requests.filter(query => query === first).length;
  assert.equal(count, 1, "Returning to the same anonymous search should reuse the short-lived cache.");
  console.log(JSON.stringify({ matchingProductRequests: count, visits: 2, result: "passed" }));
} finally {
  await browser?.close();
  server.kill();
}
