// Exercise the data workspace with synthetic API responses only.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "tests/e2e/package.json"));
const { chromium } = require("playwright");
const port = 3044, origin = `http://127.0.0.1:${port}`;
await new Promise((resolve, reject) => {
  const s = net.createServer(); s.once("error", reject); s.listen(port, "127.0.0.1", () => s.close(resolve));
});
const server = spawn(process.execPath, [path.join(root, "frontend/node_modules/next/dist/bin/next"),
  "start", "-H", "127.0.0.1", "-p", String(port)], { cwd: path.join(root, "frontend"), stdio: "ignore",
  env: { ...process.env, ASK_QA_BUILD_DIR: ".next/agri-qa-build", NEXT_TELEMETRY_DISABLED: "1" } });
let browser;
try {
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (server.exitCode !== null) throw new Error("Local Next server exited.");
    try { if ((await fetch(origin)).ok) { ready = true; break; } } catch {}
    await new Promise(r => setTimeout(r, 1000));
  }
  assert(ready);
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const commodity = { slug: "basmati-rice", name: "Basmati rice", category: "rice", varieties: [], hs_code: "100630",
    hs_version: "2022", classification_status: "review", source_url: "https://example.invalid/hs", description: "Synthetic catalog fixture" };
  for (const width of [390, 768, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: 850 } });
    await context.addInitScript(() => { localStorage.setItem("agroverse_access_token", "synthetic-admin"); });
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin === origin) return route.continue();
      if (!["localhost", "127.0.0.1"].includes(url.hostname)) return route.abort();
      const headers = { "access-control-allow-origin": origin, "access-control-allow-methods": "GET,POST,PATCH,DELETE,OPTIONS",
        "access-control-allow-headers": "authorization,content-type,x-request-id" };
      if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers });
      const p = url.pathname;
      let json = [];
      if (p.endsWith("/auth/me")) json = { user: { id: "user", full_name: "Synthetic User", email: "test@example.invalid", is_active: true },
        org: { id: "org", name: "Synthetic Org", org_type: "buyer", country: "IN" }, membership: { role: "admin" } };
      else if (p.endsWith("/agri-data/catalog")) json = { total: 1, items: [commodity] };
      else if (p.endsWith("/agri-data/prices")) json = { total: 2, items: [1, 2].map(n => ({ id: String(n), commodity_slug: "basmati-rice",
        country: "IN", market: "Synthetic market", observed_on: `2026-12-1${n}`, price: String(100 + n), currency: "INR", unit: "quintal",
        kind: "reported", source_id: "synthetic", source_url: "https://example.invalid/price", dataset_id: "fixture", retrieved_at: "2026-12-16", is_demo: true, flags: [] })) };
      else if (p.endsWith("/agri-data/trade")) json = { items: [], has_more: false };
      else if (p.endsWith("/agri-data/alerts")) json = { rules: [], events: [] };
      return route.fulfill({ json, headers });
    });
    const page = await context.newPage(), errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(origin + "/trade-intelligence/data");
    await page.getByRole("heading", { name: "Market data workspace" }).waitFor();
    await page.getByRole("button", { name: "Basmati rice · 100630" }).waitFor();
    await page.getByLabel("Include labeled demo data").check();
    await page.getByText("Price trend · Synthetic market", { exact: false }).waitFor();
    await page.getByRole("heading", { name: "Data administration" }).waitFor();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "Horizontal overflow");
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log("Passed synthetic agricultural data workspace at 390px, 768px and 1440px.");
} finally {
  await browser?.close(); server.kill();
}
