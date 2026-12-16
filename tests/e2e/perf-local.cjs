// Local-only public-page and API samples. Use perf-real-local.cjs for protected pages.
const { chromium } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");
const { performance } = require("node:perf_hooks");

const frontend = process.env.PERF_FRONTEND || "http://127.0.0.1:3001";
const api = process.env.PERF_API || "http://127.0.0.1:8001";
for (const address of [frontend, api]) {
  if (!["127.0.0.1", "localhost"].includes(new URL(address).hostname)) throw Error("Loopback only");
}
const percentile = (values, p) => [...values].sort((a, b) => a - b)[Math.ceil(values.length * p) - 1];
const round = value => Math.round(value * 100) / 100;

async function apiSamples() {
  const results = {};
  for (const endpoint of ["/health", "/ready", "/api/v1/products?page_size=20", "/api/v1/companies?page_size=20"]) {
    const timings = [];
    let failures = 0;
    for (let batch = 0; batch < 8; batch++) {
      await Promise.all(Array.from({ length: 4 }, async () => {
        const start = performance.now();
        try {
          const response = await fetch(api + endpoint, { signal: AbortSignal.timeout(15000) });
          await response.arrayBuffer();
          if (!response.ok) failures++;
        } catch { failures++; }
        timings.push(performance.now() - start);
      }));
    }
    results[endpoint] = { n: timings.length, concurrency: 4, failures,
      p50_ms: round(percentile(timings, .5)), p95_ms: round(percentile(timings, .95)) };
  }
  return results;
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.PERF_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  const results = [];
  try {
    for (const mobile of [false, true]) for (const route of ["/", "/products"]) {
      for (let sample = 0; sample < 3; sample++) {
        const protectedPage = route === "/ask" || route === "/dashboard";
        const context = await browser.newContext({ viewport: { width: mobile ? 390 : 1440, height: 900 },
          serviceWorkers: "block" });
        await context.addInitScript(({ protectedPage }) => {
          if (protectedPage) {
            localStorage.setItem("agroverse_access_token", "fixture-access");
            localStorage.setItem("agroverse_refresh_token", "fixture-refresh");
          }
          window.__perf = { lcp: null, cls: 0, eventMax: 0 };
          for (const type of ["largest-contentful-paint", "layout-shift", "event"]) {
            try {
              new PerformanceObserver(list => {
                for (const entry of list.getEntries()) {
                  if (type === "largest-contentful-paint") window.__perf.lcp = entry.startTime;
                  if (type === "layout-shift" && !entry.hadRecentInput) window.__perf.cls += entry.value;
                  if (type === "event") window.__perf.eventMax = Math.max(window.__perf.eventMax, entry.duration);
                }
              }).observe({ type, buffered: true, ...(type === "event" ? { durationThreshold: 16 } : {}) });
            } catch {}
          }
        }, { protectedPage });
        await context.route("**/*", async routeHandler => {
          const request = routeHandler.request(), url = new URL(request.url());
          if (!["127.0.0.1", "localhost"].includes(url.hostname)) return routeHandler.abort();
          if (!protectedPage || !url.pathname.includes("/api/")) return routeHandler.continue();
          const endpoint = url.pathname.replace(/^\/api\/v1/, "");
          const body = endpoint === "/auth/me" ? {
            user: { id: "fixture", full_name: "Fixture User", email: "fixture@example.com" },
            org: { id: "fixture-org", name: "Fixture Org", org_type: "buyer", country: "IN" },
            membership: { role: "buyer" },
          } : endpoint.includes("/conversations") ? [] : { items: [], total: 0, pages: 0 };
          return routeHandler.fulfill({ status: 200, contentType: "application/json",
            headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" },
            body: JSON.stringify(body) });
        });
        const page = await context.newPage();
        if (mobile) {
          const cdp = await context.newCDPSession(page);
          await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
          await cdp.send("Network.enable");
          await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 150,
            downloadThroughput: 1.6 * 1024 * 1024 / 8, uploadThroughput: 750 * 1024 / 8 });
        }
        await page.goto(frontend + route, { waitUntil: "load", timeout: 90000 });
        await page.waitForTimeout(1000);
        const metrics = await page.evaluate(() => {
          const nav = performance.getEntriesByType("navigation")[0];
          const resources = performance.getEntriesByType("resource");
          return { lcp_ms: window.__perf.lcp, cls: window.__perf.cls, ttfb_ms: nav.responseStart,
            load_ms: nav.loadEventEnd, transfer_bytes: nav.transferSize + resources.reduce((sum, r) => sum + r.transferSize, 0),
            js_bytes: resources.filter(r => /\.js(?:\?|$)/.test(r.name)).reduce((sum, r) => sum + r.transferSize, 0) };
        });
        results.push({ route, mobile, sample, ...metrics });
        await context.close();
      }
    }
  } finally { await browser.close(); }
  const output = { date: new Date().toISOString(), conditions: "Local dev server, cold browser contexts; mobile 4x CPU / 150ms / 1.6Mbps",
    browser: results, api: await apiSamples() };
  const file = path.resolve(__dirname, "../../artifacts/performance", process.argv[2] || "baseline.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(output, null, 2));
  console.log(JSON.stringify(output.api, null, 2));
  console.log("Saved", file);
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
