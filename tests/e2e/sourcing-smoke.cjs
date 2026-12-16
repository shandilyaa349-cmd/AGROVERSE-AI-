// Local browser smoke test with synthetic, intercepted API responses.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

const base = process.env.SOURCING_TEST_URL || "http://localhost:3111";
const product = { id: "product-1", company_id: "supplier-1", title: "Synthetic basmati rice",
  company_name: "Synthetic supplier", unit: "mt", moq: 25, price_min_usd: 800, variety_grade: "1121" };
const row = { id: "supplier-1", product_id: product.id, title: product.company_name, subtitle: product.title,
  href: "/companies/supplier-1", updated_at: "2026-01-01T00:00:00Z", verification: "unverified", is_demo: true,
  evidence: [{ scope: "Business registration", status: "expired", checked_at: "2025-01-01T00:00:00Z", source_url: "https://example.org/registry" }],
  details: { origin: "IN", moq: "25", unit: "mt" }, match: { score: 80, coverage: 80,
    factors: [{ factor: "commodity", state: "match", reason: "Declared commodity matches." }] } };

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.SOURCING_TEST_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "test-access");
        localStorage.setItem("agroverse_refresh_token", "test-refresh");
      });
      const json = (route, value, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(value) });
      const requests = [], errors = [];
      let searches = [];
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        const path = url.pathname.replace(/^\/api\/v1/, "");
        requests.push(path);
        if (path === "/auth/me") return json(route, { user: { id: "user", full_name: "Test Buyer", email: "test@example.com" },
          org: { id: "org", name: "Test Org", org_type: "both" }, membership: { role: "buyer" } });
        if (path === "/sourcing/preferences") return json(route, { criteria: {}, feedback_enabled: true, source: "defaults" });
        if (path === "/sourcing/searches" && req.method() === "POST") {
          const saved = { ...req.postDataJSON(), id: "search-1", paused: false, new_count: 0, new_ids: [], checked_at: null };
          searches.push(saved); return json(route, saved, 201);
        }
        if (path === "/sourcing/searches") return json(route, { items: searches });
        if (path === "/sourcing/searches/search-1" && req.method() === "PATCH") {
          searches = searches.map(s => ({ ...s, paused: url.searchParams.get("paused") === "true" }));
          return json(route, searches[0]);
        }
        if (path === "/sourcing/topics") return json(route, { items: [] });
        if (path === "/sourcing/parse") return json(route, { criteria: { category: "rice", origin: "IN", destination: "AE" }, kind: "suppliers", missing: [] });
        if (path.startsWith("/sourcing/recommendations/")) return json(route, { items: [row], total: 1, truncated: false });
        if (path === "/products/product-1") return json(route, product);
        if (path === "/leads") return json(route, { id: "lead" }, 201);
        if (url.pathname.includes("/conversations")) return json(route, []);
        return json(route, []);
      });
      const page = await context.newPage();
      page.on("pageerror", e => errors.push(e.message));
      await page.goto(base + "/sourcing", { waitUntil: "domcontentloaded" });
      await page.getByRole("heading", { name: "Recommendations for your trade" }).waitFor();
      await page.getByLabel("Trade question").fill("Find rice suppliers in India for UAE");
      await page.getByRole("button", { name: "Suggest filters" }).click();
      await page.getByRole("button", { name: "Use proposed filters" }).click();
      await page.getByText("Identity evidence", { exact: true }).first().click();
      await page.getByRole("link", { name: /Public source/ }).first().waitFor();
      await page.getByText("Why this matches", { exact: false }).first().click();
      await page.getByText("Declared commodity matches.").first().waitFor();
      await page.getByRole("button", { name: "Save", exact: true }).first().click();
      await page.getByText("Saved to your shortlist.").waitFor();
      await page.getByRole("button", { name: "Compare", exact: true }).first().click();
      await page.getByRole("region", { name: "Supplier comparison" }).waitFor();
      await page.getByLabel("Search name").fill("India UAE rice");
      await page.getByRole("button", { name: "Save current search" }).click();
      await page.getByText("Search saved and scheduled.").waitFor();
      await page.getByRole("button", { name: "Pause", exact: true }).click();
      await page.getByText(/Paused · Checked/).waitFor();
      assert(requests.includes("/sourcing/parse") && requests.includes("/leads"));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, "Overflow at " + width);
      assert.deepEqual(errors, []);
      console.log("Sourcing smoke passed at " + width + "px");
      await context.close();
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
