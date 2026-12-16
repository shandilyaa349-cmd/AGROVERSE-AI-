// Local Chromium mobile and PWA checks. All API responses are synthetic.
const { chromium, devices } = require("@playwright/test");
const assert = require("node:assert/strict");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "../..");
const target = new URL(process.env.PWA_TEST_URL || "http://127.0.0.1:3028");
const screenshots = process.env.PWA_ARTIFACT_DIR || path.join(root, "artifacts", "mobile-pwa");
let revision = 0;
const server = http.createServer((req, res) => {
  if (req.url === "/sw.js") {
    res.writeHead(200, { "content-type": "application/javascript", "cache-control": "no-cache" });
    res.end(fs.readFileSync(path.join(root, "frontend/public/sw.js"), "utf8") + "\n// test revision " + revision);
    return;
  }
  const upstream = http.request({ hostname: target.hostname, port: target.port, path: req.url,
    method: req.method, headers: { ...req.headers, host: target.host } }, response => {
    res.writeHead(response.statusCode, response.headers); response.pipe(res);
  });
  upstream.on("error", () => { res.writeHead(502); res.end(); });
  req.pipe(upstream);
});

const account = { user: { id: "synthetic-user", full_name: "Mobile Tester", email: "mobile@example.org" },
  org: { id: "synthetic-org", name: "Synthetic Buyer", org_type: "buyer" }, membership: { role: "buyer" } };
const product = { id: "synthetic-product", company_id: "synthetic-company", title: "Synthetic Basmati Rice",
  category_slug: "rice", hs_code: "100630", origin_country: "IN", moq: 10, unit: "mt",
  availability_status: "available", is_demo: true, company_name: "Synthetic Supplier" };
const rfq = { id: "synthetic-rfq", buyer_org_id: "synthetic-org", title: "Synthetic Rice RFQ", category_slug: "rice",
  quantity: 100, unit: "mt", destination_country: "AE", incoterm: "FOB", status: "quoted", is_demo: true };
const quote = { id: "synthetic-quote", rfq_id: rfq.id, supplier_org_id: "synthetic-supplier", supplier_company_name: "Synthetic Supplier",
  unit_price: 500, currency: "USD", quantity_offered: 100, moq_offered: 10, unit: "mt", incoterm: "FOB", lead_time_days: 14, status: "submitted", is_demo: true };
const order = { id: "synthetic-order", order_number: "TEST-001", buyer_org_id: "synthetic-org", supplier_org_id: "synthetic-supplier",
  product_title: "Synthetic Basmati Rice", category_slug: "rice", quantity: 100, unit: "mt", agreed_unit_price: 500, agreed_total: 50000,
  currency: "USD", incoterm: "FOB", status: "agreed", payment_terms_note: "Manual", is_demo: true,
  shipment_statuses: [{ id: "synthetic-milestone", order_id: "synthetic-order", record_type: "shipment", doc_or_milestone_name: "Port dispatch", status: "pending" }] };

async function mockApi(context, state) {
  await context.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return url.hostname === "127.0.0.1" ? route.continue() : route.abort();
    if (state.offline) return route.abort("internetdisconnected");
    const json = body => route.fulfill({ status: 200, json: body, headers: {
      "access-control-allow-origin": "*", "access-control-allow-headers": "*",
      "access-control-allow-methods": "GET, POST, PATCH, DELETE, OPTIONS" } });
    if (req.method() === "OPTIONS") return json({});
    if (url.pathname.endsWith("/auth/me")) return json(account);
    if (url.pathname.endsWith("/auth/login")) return json({ ...account, access_token: "synthetic-access", refresh_token: "synthetic-refresh" });
    if (url.pathname.endsWith("/auth/logout")) return json({ status: "ok" });
    if (url.pathname.endsWith("/providers/status")) return json({});
    if (url.pathname === "/api/v1/products") return json({ items: [product], total: 1 });
    if (url.pathname === "/api/v1/products/synthetic-product") return json(product);
    if (url.pathname === "/api/v1/rfqs/synthetic-rfq") return json(rfq);
    if (url.pathname === "/api/v1/rfqs/synthetic-rfq/quotes") return json([quote]);
    if (url.pathname === "/api/v1/orders/synthetic-order") return json(order);
    if (url.pathname.startsWith("/api/ask/")) return json([]);
    if (url.pathname.includes("/notifications")) return json({ items: [{ id: "notice-1", title: "Synthetic quote",
      body: "A local test notification.", is_read: false, created_at: "2026-12-01T00:00:00Z" }], total: 1 });
    if (url.pathname.includes("/integrations") || url.pathname.includes("/leads")) return json([]);
    return json({ items: [], total: 0 });
  });
}

async function main() {
  fs.mkdirSync(screenshots, { recursive: true });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const base = "http://127.0.0.1:" + server.address().port;
  const browser = await chromium.launch({ executablePath: process.env.PWA_TEST_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  try {
    for (const width of [375, 390, 430, 768]) {
      const context = await browser.newContext({ ...devices["Pixel 7"], viewport: { width, height: 844 } });
      await context.addInitScript(() => {
        if (!sessionStorage.getItem("fixture-seeded")) {
          localStorage.setItem("agroverse_access_token", "synthetic-access");
          localStorage.setItem("agroverse_refresh_token", "synthetic-refresh");
          sessionStorage.setItem("fixture-seeded", "1");
        }
      });
      const state = { offline: false };
      await mockApi(context, state);
      const page = await context.newPage();
      await page.goto(base + "/", { waitUntil: "networkidle" });
      const nav = page.getByRole("navigation", { name: "Mobile primary navigation" });
      await nav.waitFor();
      const noOverflow = async () => assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, "page overflow " + width);
      await noOverflow();
      if (width === 390) await page.screenshot({ path: path.join(screenshots, "home-390.png") });
      const metrics = await page.evaluate(() => ({
        dom_ms: Math.round(performance.getEntriesByType("navigation")[0].domContentLoadedEventEnd),
        js_transfer_bytes: performance.getEntriesByType("resource").filter(x => x.name.includes(".js")).reduce((sum, x) => sum + x.transferSize, 0)
      }));
      await nav.getByRole("link", { name: "Marketplace" }).click();
      await page.getByRole("button", { name: "Filters", exact: true }).click();
      await page.locator("#filter-q").fill("rice");
      await page.waitForURL(/q=rice/);
      await page.getByText("Synthetic Basmati Rice", { exact: true }).first().waitFor();
      await noOverflow();
      if (width === 390) await page.screenshot({ path: path.join(screenshots, "marketplace-390.png") });
      await page.getByRole("link", { name: "Synthetic Basmati Rice", exact: true }).click();
      await page.waitForURL(/\/products\/synthetic-product/);
      await page.goBack();
      await page.waitForURL(/q=rice/);
      assert.equal(await page.locator("#filter-q").inputValue(), "rice");
      await nav.getByRole("link", { name: "ASK AI" }).click();
      await page.getByRole("button", { name: "Open conversation sidebar" }).click();
      await page.getByRole("dialog", { name: "Conversation sidebar" }).waitFor();
      await page.getByRole("button", { name: "Close sidebar" }).click();
      await page.getByLabel("Research question").fill("Synthetic rice research");
      assert.equal(await page.getByRole("button", { name: "Send question" }).isVisible(), true, "composer must remain accessible");
      await noOverflow();
      if (width === 390) await page.screenshot({ path: path.join(screenshots, "ask-390.png") });
      if (width === 390) {
        state.offline = true;
        await context.setOffline(true);
        await page.getByRole("button", { name: "Send question" }).click();
        try {
          await page.getByRole("alert").filter({ hasText: /Unable to connect|check your connection/i }).first().waitFor({ timeout: 8000 });
        } catch (error) {
          console.error("ASK offline state:", (await page.locator("body").innerText()).slice(-5000));
          throw error;
        }
        assert.equal(await page.getByLabel("Research question").inputValue(), "Synthetic rice research");
        state.offline = false;
        await context.setOffline(false);
      }
      await page.getByLabel("Research question").blur();
      await nav.getByRole("link", { name: "RFQs" }).click();
      await page.getByRole("button", { name: /new agricultural rfq/i }).click();
      await page.getByLabel("RFQ title").waitFor();
      await noOverflow();
      await nav.getByRole("button", { name: "More" }).click();
      await page.getByRole("dialog", { name: "More from AGROVERSE" }).getByRole("link", { name: "Notifications" }).click();
      await page.getByRole("button", { name: /Unread/ }).click();
      await page.getByRole("button", { name: "Mark Read", exact: true }).click();
      await page.getByText("There are no unread notifications.").waitFor();
      if (width === 390) {
        await page.goto(base + "/rfqs/synthetic-rfq");
        await page.getByRole("heading", { name: /Side-by-Side Quote Comparison/ }).waitFor();
        assert.equal(await page.locator(".quote-comparison td").first().evaluate(el => getComputedStyle(el).display), "grid");
        await noOverflow();
        await page.goto(base + "/orders/synthetic-order");
        await page.getByText("Updates are entered manually and do not include live carrier tracking.").waitFor();
        await page.getByText("Port dispatch", { exact: true }).waitFor();
        await noOverflow();
        await page.evaluate(() => {
          const event = new Event("beforeinstallprompt", { cancelable: true });
          event.prompt = async () => { window.installPromptCalled = true; };
          event.userChoice = Promise.resolve({ outcome: "accepted" });
          window.dispatchEvent(event);
        });
        await nav.getByRole("button", { name: "More" }).click();
        await page.getByRole("dialog", { name: "More from AGROVERSE" }).getByRole("button", { name: "Install app" }).click();
        assert.equal(await page.evaluate(() => window.installPromptCalled), true);
        await page.getByRole("button", { name: "Close more menu" }).click();
        await page.evaluate(() => navigator.serviceWorker.ready);
        await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
        const manifest = await page.evaluate(async () => (await fetch("/manifest.webmanifest")).json());
        assert.equal(manifest.display, "standalone");
        const cached = await page.evaluate(async () => {
          const keys = await caches.keys();
          return (await Promise.all(keys.map(async key => (await (await caches.open(key)).keys()).map(r => r.url)))).flat();
        });
        assert(cached.some(url => url.endsWith("/offline-shell.html")));
        assert(!cached.some(url => /\/api\/|\/ask\?|\/orders\//.test(url)), "private cache entry");
        await context.setOffline(true);
        await page.goto(base + "/products?offline_probe=1");
        await page.getByRole("heading", { name: "You’re offline" }).waitFor();
        await context.setOffline(false);
        await page.getByRole("button", { name: "Retry this page" }).click();
        await page.waitForURL(/offline_probe=1/);
        await page.waitForLoadState("domcontentloaded");
        revision++;
        await page.evaluate(async () => (await navigator.serviceWorker.ready).update());
        await page.getByRole("button", { name: "Update", exact: true }).waitFor({ timeout: 15000 });
        await page.getByRole("button", { name: "Update", exact: true }).click();
        await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
        await nav.getByRole("button", { name: "More" }).click();
        await page.getByRole("button", { name: "Sign out" }).click();
        await page.waitForURL(base + "/");
        assert.equal(await page.evaluate(() => localStorage.getItem("agroverse_access_token")), null);
        assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(k => k.startsWith("agroverse:ask-pending:"))), false);
        await page.goto(base + "/orders/synthetic-order");
        await page.getByText(/Sign in to view this agreed trade order record/i).waitFor();
        assert.equal(await page.getByText("Port dispatch", { exact: true }).count(), 0);
        await page.goto(base + "/");
        await nav.getByRole("button", { name: "More" }).click();
        await page.getByRole("link", { name: "Sign in", exact: true }).click();
        await page.locator("#login-email").fill("mobile@example.org");
        await page.locator("#login-password").fill("SyntheticPassword123!");
        await page.getByRole("button", { name: /sign in/i }).last().click();
        await page.waitForURL(/\/dashboard/);
      }
      await context.close();
      console.log("PASS", width + "px", JSON.stringify(metrics));
    }
    const slow = await browser.newContext({ ...devices["Pixel 7"], viewport: { width: 390, height: 844 } });
    await mockApi(slow, { offline: false });
    const slowPage = await slow.newPage();
    const cdp = await slow.newCDPSession(slowPage);
    await cdp.send("Network.enable");
    await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 150,
      downloadThroughput: 200000, uploadThroughput: 93750 });
    await slowPage.goto(base + "/", { waitUntil: "domcontentloaded" });
    await slowPage.getByRole("navigation", { name: "Mobile primary navigation" }).waitFor();
    console.log("PASS throttled 150ms / 1.6Mbps", await slowPage.evaluate(() =>
      Math.round(performance.getEntriesByType("navigation")[0].domContentLoadedEventEnd)));
    await slow.close();
    const ios = await browser.newContext({ ...devices["iPhone 13"] });
    await mockApi(ios, { offline: false });
    const iosPage = await ios.newPage();
    await iosPage.goto(base + "/", { waitUntil: "networkidle" });
    await iosPage.getByRole("navigation", { name: "Mobile primary navigation" }).getByRole("button", { name: "More" }).click();
    const more = iosPage.getByRole("dialog", { name: "More from AGROVERSE" });
    await more.getByRole("button", { name: "Install app" }).click();
    await more.getByText("In Safari, tap Share, then Add to Home Screen.").waitFor();
    await more.getByRole("button", { name: "Close more menu" }).click();
    await iosPage.setViewportSize({ width: 700, height: 390 });
    assert.equal(await iosPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, "landscape overflow");
    await iosPage.setViewportSize({ width: 390, height: 844 });
    await iosPage.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
    assert.equal(await iosPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, "200% text zoom overflow");
    await ios.close();
    console.log("PASS iOS guidance, landscape and 200% text zoom (Chromium emulation)");
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; server.close(); });
