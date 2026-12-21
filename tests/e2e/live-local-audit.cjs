// Read-only browser audit of the local preview. No accounts or external providers are used.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "../..");
const app = path.join(root, "frontend/src/app");
const base = new URL(process.env.LOCAL_AUDIT_URL || "http://127.0.0.1:3001");
if (!["localhost", "127.0.0.1", "[::1]"].includes(base.hostname)) throw new Error("Local URLs only");
function routes(dir, segments = []) {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const result = entries.some(e => e.isFile() && e.name === "page.tsx") ? ["/" + segments.join("/")] : [];
  for (const entry of entries) {
    if (!entry.isDirectory() || entry.name.startsWith("_") || entry.name.includes("[") || entry.name.startsWith("@")) continue;
    result.push(...routes(path.join(dir, entry.name), entry.name.startsWith("(") ? segments : [...segments, entry.name]));
  }
  return result;
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  for (const endpoint of ["/api/v1/health", "/api/v1/products?include_demo=false&page=1&page_size=12",
    "/api/v1/companies?company_type=supplier&include_demo=false&page=1&page_size=6",
    "/api/v1/rfqs/public?include_demo=false&page=1&page_size=6"]) {
    const response = await context.request.get(new URL(endpoint, base).href);
    assert.equal(response.status(), 200, `Local preview API proxy failed for ${endpoint}`);
    assert.match(response.headers()["content-type"] || "", /application\/json/, `Expected JSON for ${endpoint}`);
  }
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    return url.origin === base.origin ? route.continue() : route.abort();
  });
  const page = await context.newPage();
  let failures = [], exceptions = [], current = "";
  page.on("response", response => {
    const url = new URL(response.url());
    if (response.status() >= 400) failures.push(`${response.status()} ${url.pathname}`);
  });
  page.on("pageerror", error => exceptions.push(error.message.slice(0, 200)));
  const results = [];
  const samples = ["/language/en", "/language/hi", "/language/ar", "/language/fr", "/language/es", "/language/pt",
    "/solutions/buyers", "/solutions/suppliers", "/solutions/trade-intelligence"];
  for (const [endpoint, prefix, field] of [
    ["/api/v1/products?page_size=1", "/products/", "id"],
    ["/api/v1/companies?page_size=1", "/companies/", "id"],
    ["/api/v1/rfqs/public?page_size=1", "/rfqs/", "id"],
    ["/api/v1/support/articles", "/help/", "slug"],
  ]) {
    const response = await context.request.get(new URL(endpoint, base).href);
    if (response.ok()) {
      const body = await response.json();
      const item = (body.items || [])[0];
      if (item?.[field]) samples.push(prefix + encodeURIComponent(item[field]));
    }
  }
  const allRoutes = [...new Set([...routes(app), ...samples])].sort();
  for (current of allRoutes) {
    failures = []; exceptions = [];
    try {
      const response = await page.goto(new URL(current, base).href, { waitUntil: "domcontentloaded", timeout: 20000 });
      await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
      const state = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        alerts: [...document.querySelectorAll('[role="alert"]')].map(e => e.textContent.trim().slice(0, 160)).filter(Boolean),
      }));
      results.push({ route: current, status: response?.status(), final: new URL(page.url()).pathname,
        ...state, failures: [...new Set(failures)], exceptions: [...new Set(exceptions)] });
    } catch (error) { results.push({ route: current, error: error.message.slice(0, 160) }); }
  }
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(base.href, { waitUntil: "networkidle", timeout: 20000 });
    results.push({ route: `home@${width}`, overflow: await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1) });
  }
  const output = path.join(root, "tmp/preview/live-audit.json");
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, JSON.stringify(results, null, 2));
  console.log(`Checked ${allRoutes.length} routes. Report: ${output}`);
  console.log(JSON.stringify(results.filter(r => r.error || r.overflow || r.failures?.length || r.exceptions?.length || r.alerts?.length), null, 2));
  await browser.close();
})().catch(error => { console.error(error.message); process.exitCode = 1; });
