// Browser checks use synthetic API responses and an existing local Next build.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "tests/e2e/package.json"));
const { chromium } = require("playwright");
const port = 3045, origin = `http://127.0.0.1:${port}`;
await new Promise((resolve, reject) => {
  const s = net.createServer(); s.once("error", reject); s.listen(port, "127.0.0.1", () => s.close(resolve));
});
const server = spawn(process.execPath, [path.join(root, "frontend/node_modules/next/dist/bin/next"),
  "start", "-H", "127.0.0.1", "-p", String(port)], { cwd: path.join(root, "frontend"), stdio: "ignore",
  env: { ...process.env, ASK_QA_BUILD_DIR: ".next-bi-check", NEXT_TELEMETRY_DISABLED: "1" } });
let browser;
try {
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (server.exitCode !== null) throw new Error("Local Next server exited.");
    try { if ((await fetch(origin)).ok) { ready = true; break; } } catch {}
    await new Promise(r => setTimeout(r, 1000));
  }
  assert(ready, "Local Next server did not start");
  browser = await chromium.launch({ channel: "msedge", headless: true });
  for (const width of [375, 390, 768, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: 850 } });
    await context.addInitScript(() => localStorage.setItem("agroverse_access_token", "synthetic-admin"));
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin === origin) return route.continue();
      if (!["localhost", "127.0.0.1"].includes(url.hostname)) return route.abort();
      const headers = { "access-control-allow-origin": origin, "access-control-allow-methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
        "access-control-allow-headers": "authorization,content-type,x-request-id" };
      if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers });
      const p = url.pathname;
      let json = [];
      if (p.endsWith("/auth/me")) json = { user: { id: "user", full_name: "Synthetic User", email: "test@example.invalid", is_active: true },
        org: { id: "org", name: "Synthetic Org", org_type: "buyer", country: "IN" }, membership: { role: "admin" } };
      else if (p.endsWith("/business-intelligence")) json = {
        generated_at: "2026-12-20T12:00:00Z", metrics: { active_buyers: 1, active_suppliers: 1, active_rfqs: 2,
          pending_quotations: 1, orders: 1, shipments: 1, conversion_pct: 50, research: {}, document_observations: 1, verified_documents: 0 },
        trend: [{ week: "2026-12-14", rfqs: 2 }], volume: [{ commodity: "rice", unit: "tonne", quantity: "10", observations: 1 }],
        alerts: [], external_trade: [], financial: { order_values: [], logistics_costs: [], paid_invoices: [], ai_costs: [] }, definitions: {} };
      else if (p.endsWith("/business-intelligence/suppliers")) json = { total: 0, items: [] };
      else if (p.endsWith("/business-intelligence/parties")) json = { buyers: [], suppliers: [] };
      else if (p.includes("/business-intelligence/records/")) json = { total: 0, items: [] };
      return route.fulfill({ json, headers });
    });
    const page = await context.newPage(), errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(origin + "/business-intelligence");
    await page.getByRole("heading", { name: "Business Intelligence", exact: true }).waitFor();
    await page.getByText("Organizations with RFQ activity").waitFor();
    await page.getByRole("button", { name: "View records" }).first().click();
    await page.getByText("No matching records.").waitFor();
    await page.getByText("Customize and save dashboard").click();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `Overflow at ${width}px`);
    await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `Dark overflow at ${width}px`);
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log("Synthetic BI browser checks passed at 375, 390, 768 and 1440px.");
} finally {
  await browser?.close(); server.kill();
}
