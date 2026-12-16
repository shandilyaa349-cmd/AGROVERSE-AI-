// Production build, isolated local API and synthetic account. Never calls external services.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const base = "http://127.0.0.1:3002";
const api = "http://127.0.0.1:8003";
const out = path.resolve(__dirname, "../../artifacts/performance");
if (!process.env.PERF_TOKEN || !process.env.PERF_CONVERSATION) throw Error("Isolated fixture required");

async function main() {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" });
  const results = [];
  const throttled = process.env.PERF_THROTTLE === "1";
  try {
    for (const width of (throttled ? [390] : [375, 390, 768, 1024, 1440])) for (const route of ["/", "/products", "/ask", "/dashboard"]) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block" });
      await context.addInitScript(token => {
        localStorage.setItem("agroverse_access_token", token);
        window.__measure = { lcp: null, cls: 0, events: [] };
        for (const type of ["largest-contentful-paint", "layout-shift", "event"]) {
          try {
            new PerformanceObserver(list => {
              for (const e of list.getEntries()) {
                if (type === "largest-contentful-paint") window.__measure.lcp = e.startTime;
                if (type === "layout-shift" && !e.hadRecentInput) window.__measure.cls += e.value;
                if (type === "event" && e.interactionId) window.__measure.events.push(e.duration);
              }
            }).observe({ type, buffered: true, ...(type === "event" ? { durationThreshold: 16 } : {}) });
          } catch {}
        }
      }, process.env.PERF_TOKEN);
      await context.route("**/*", async handler => {
        const url = new URL(handler.request().url());
        if (!["127.0.0.1", "localhost"].includes(url.hostname)) return handler.abort();
        if (!url.pathname.startsWith("/api/")) return handler.continue();
        if (handler.request().method() === "OPTIONS") return handler.fulfill({ status: 204, headers: {
          "access-control-allow-origin": "*", "access-control-allow-headers": "*",
          "access-control-allow-methods": "GET,POST,PATCH,DELETE,OPTIONS" } });
        const response = await handler.fetch({ url: api + url.pathname + url.search });
        return handler.fulfill({ response, headers: { ...response.headers(),
          "access-control-allow-origin": "*", "access-control-allow-headers": "*" } });
      });
      const page = await context.newPage();
      if (throttled) {
        const cdp = await context.newCDPSession(page);
        await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
        await cdp.send("Network.enable");
        await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 150,
          downloadThroughput: 1.6 * 1024 * 1024 / 8, uploadThroughput: 750 * 1024 / 8 });
      }
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      const suffix = route === "/ask" ? "?conv=" + process.env.PERF_CONVERSATION : "";
      await page.goto(base + route + suffix, { waitUntil: "networkidle", timeout: 90000 });
      await page.locator("main h1").first().waitFor();
      await page.waitForTimeout(800);
      const metrics = await page.evaluate(() => {
        const nav = performance.getEntriesByType("navigation")[0];
        const resources = performance.getEntriesByType("resource");
        return { lcp_ms: window.__measure.lcp, cls: window.__measure.cls, ttfb_ms: nav.responseStart,
          js_bytes: resources.filter(r => /\.js(?:\?|$)/.test(r.name)).reduce((s, r) => s + r.transferSize, 0),
          heap_used_bytes: performance.memory?.usedJSHeapSize ?? null,
          overflow: document.documentElement.scrollWidth > innerWidth };
      });
      assert.equal(metrics.overflow, false, `Horizontal overflow at ${width} ${route}`);
      assert.equal(errors.length, 0, `Page errors at ${width} ${route}: ${errors.join(", ")}`);
      if (route === "/ask") {
        await page.getByRole("button", { name: "Load earlier messages" }).click();
        await page.getByText("Synthetic message 00", { exact: true }).waitFor();
        if (width < 901) {
          await page.getByRole("button", { name: "Open conversation sidebar" }).click();
          await page.getByRole("button", { name: "Close sidebar" }).click();
        }
        await page.waitForTimeout(250);
        metrics.interaction_max_ms = await page.evaluate(() =>
          window.__measure.events.length ? Math.max(...window.__measure.events) : null);
      }
      if (width === 390 || width === 1440) await page.screenshot({
        path: path.join(out, `real-${width}-${route.slice(1) || "home"}.png`) });
      results.push({ width, route, ...metrics });
      await context.close();
    }
  } finally { await browser.close(); }
    fs.writeFileSync(path.join(out, throttled ? "throttled-browser.json" : "real-browser.json"), JSON.stringify(results, null, 2));
  console.log("Production browser checks passed at 375, 390, 768, 1024 and 1440px");
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
