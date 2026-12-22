// Run against the isolated local preview only. No external providers are called.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await context.newPage();
    const paths = ["/api/v1/products", "/api/v1/companies", "/api/v1/rfqs/public"];
    const recovered = new Set();
    let interrupted = true;
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== "http://127.0.0.1:3100") return route.abort();
      if (paths.includes(url.pathname)) {
        if (interrupted) return route.abort("internetdisconnected");
        recovered.add(url.pathname);
      }
      return route.continue();
    });
    await page.goto("http://127.0.0.1:3100/", { waitUntil: "domcontentloaded" });
    await page.getByText("Connection interrupted").first().waitFor({ timeout: 20000 });
    assert.equal(await page.getByText("NETWORK_UNREACHABLE").count(), 0);
    interrupted = false;
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await page.getByText("Connection interrupted").first().waitFor({ state: "hidden", timeout: 20000 });
    assert.equal(recovered.size, 3, "All three public sections should recover");
    console.log("PASS: mobile homepage shows recovery status and restores all three sections");
    await context.close();
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
