// Local lab measurements only. All API responses are synthetic.
const { chromium } = require("@playwright/test");

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.PWA_TEST_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  try {
    for (const path of ["/", "/products", "/ask"]) {
      const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" });
      await context.addInitScript(() => {
        window.labMetrics = { lcp: null, cls: 0, interactionMax: null };
        for (const type of ["largest-contentful-paint", "layout-shift", "event"]) {
          try {
            new PerformanceObserver(list => {
              for (const entry of list.getEntries()) {
                if (type === "largest-contentful-paint") window.labMetrics.lcp = Math.round(entry.startTime);
                if (type === "layout-shift" && !entry.hadRecentInput) window.labMetrics.cls += entry.value;
                if (type === "event" && entry.interactionId) window.labMetrics.interactionMax =
                  Math.max(window.labMetrics.interactionMax || 0, entry.duration);
              }
            }).observe({ type, buffered: true, ...(type === "event" ? { durationThreshold: 16 } : {}) });
          } catch { /* Unsupported observer. */ }
        }
      });
      const base = process.env.PWA_TEST_URL || "http://127.0.0.1:3028";
      const origin = new URL(base).origin;
      await context.route("**/*", route => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith("/api/")) return route.fulfill({ json: { items: [], total: 0 },
          headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } });
        return url.origin === origin ? route.continue() : route.abort();
      });
      const page = await context.newPage();
      await page.goto(base + path, { waitUntil: "networkidle" });
      await page.waitForTimeout(500);
      await page.getByRole("navigation", { name: "Mobile primary navigation" }).getByRole("button", { name: "More" }).click();
      await page.waitForTimeout(300);
      console.log(path, await page.evaluate(() => ({ ...window.labMetrics, cls: +window.labMetrics.cls.toFixed(4),
        dom: Math.round(performance.getEntriesByType("navigation")[0].domContentLoadedEventEnd) })));
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
