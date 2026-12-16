// Browser smoke tests with synthetic, intercepted API responses. No external requests.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

const companies = Array.from({ length: 14 }, (_, i) => ({
  id: "buyer-" + i, organization_id: "org-b-" + i, display_name: "Rice Buyer " + i,
  company_type: "buyer", country: "AE", primary_categories: ["rice"],
  verification_status: "unverified", moderation_status: "approved", is_demo: false,
}));
const products = Array.from({ length: 5 }, (_, i) => ({
  id: "product-" + i, company_id: "supplier-" + i, organization_id: "org-s-" + i,
  title: "Basmati Rice " + i, company_name: "Rice Supplier " + i, category_slug: "rice",
  hs_code: "100630", origin_country: "IN", moq: 5, unit: "mt", price_min_usd: i ? null : 800,
  availability_status: "in_stock", company_verification_status: "unverified",
  moderation_status: "approved", is_demo: false, destination_markets: ["GLOBAL"],
}));

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.FINDER_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 }, acceptDownloads: true });
      const leads = [];
      const requests = [];
      const errors = [];
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "test-token");
        localStorage.setItem("agroverse_refresh_token", "test-refresh");
      });
      const json = (route, data, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(data) });
      await context.route("**/*", async route => {
        const req = route.request();
        const url = new URL(req.url());
        const path = url.pathname.replace(/^\/api\/v1/, "");
        if (!url.pathname.startsWith("/api/")) {
          return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        }
        requests.push({ path, query: url.searchParams, method: req.method() });
        if (path === "/auth/me") return json(route, {
          user: { id: "user", full_name: "Test Buyer", email: "test@example.com" },
          org: { id: "org", name: "Test Org", org_type: "both" }, membership: { role: "buyer" },
        });
        if (path === "/leads" && req.method() === "POST") {
          const body = req.postDataJSON();
          const item = body.target_type === "product" ? products.find(p => p.id === body.target_id) : companies.find(c => c.id === body.target_id);
          const lead = { ...body, id: "lead-" + leads.length, company_type: item.company_type,
            target_title: item.title || item.display_name,
            target_category: "rice", target_subtitle: item.company_name ? "HS 100630 • " + item.company_name : "Buyer • UAE" };
          leads.push(lead);
          return json(route, lead, 201);
        }
        if (path === "/leads") return json(route, leads);
        if (path.startsWith("/leads/") && req.method() === "DELETE") {
          const index = leads.findIndex(l => l.id === path.split("/").at(-1));
          if (index >= 0) leads.splice(index, 1);
          return route.fulfill({ status: 204 });
        }
        if (path === "/companies" || path === "/products") {
          let rows = path === "/companies" ? companies : products;
          const q = url.searchParams;
          if (q.get("company_id")) rows = rows.filter(p => p.company_id === q.get("company_id"));
          if (q.get("has_price")) rows = rows.filter(p => (p.price_min_usd != null) === (q.get("has_price") === "true"));
          if (q.get("country_code")) rows = rows.filter(c => c.country === q.get("country_code"));
          const page = Number(q.get("page") || 1), size = Number(q.get("page_size") || 12);
          return json(route, { items: rows.slice((page - 1) * size, page * size), total: rows.length, page, page_size: size });
        }
        if (path.startsWith("/products/")) return json(route, products.find(p => p.id === path.split("/").at(-1)));
        if (path.startsWith("/companies/")) return json(route, companies.find(c => c.id === path.split("/").at(-1)));
        if (path === "/rfqs/public") return json(route, { items: [], total: 0, page: 1, page_size: 12 });
        return json(route, []);
      });
      const page = await context.newPage();
      page.on("pageerror", e => errors.push(e.message));
      await page.goto("http://localhost:3001/buyers", { waitUntil: "domcontentloaded" });
      await page.getByRole("heading", { name: "Buyer Finder" }).waitFor();
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.getByText("Page 2 of 2").waitFor();
      await page.getByRole("button", { name: "Advanced filters" }).click();
      await page.getByLabel("Country", { exact: true }).selectOption("AE");
      await Promise.all([
        page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/companies" && new URL(r.url()).searchParams.get("country_code") === "AE"),
        page.getByRole("button", { name: "Apply filters" }).click(),
      ]);
      await page.waitForFunction(() => location.search.includes("country=AE"));
      assert(requests.some(r => r.path === "/companies" && r.query.get("country_code") === "AE"));
      await page.getByRole("button", { name: "Save buyer" }).first().click();
      await page.getByText("Rice Buyer 0 saved to your shortlist.").waitFor();
      await page.getByRole("link", { name: "Draft inquiry" }).first().click();
      await page.getByRole("heading", { name: "Send Direct Inquiry" }).waitFor();
      assert.equal(await page.getByRole("button", { name: "Send Inquiry" }).isDisabled(), true);
      await page.goBack();
      await page.waitForFunction(() => location.search.includes("country=AE"));
      await page.goto("http://localhost:3001/suppliers", { waitUntil: "domcontentloaded" });
      await page.getByRole("button", { name: "Compare supplier" }).nth(1).waitFor();
      await page.getByRole("button", { name: "Compare supplier" }).first().click();
      await page.getByRole("button", { name: "Compare supplier" }).first().click();
      await page.getByRole("region", { name: "Supplier comparison" }).waitFor();
      await page.getByRole("button", { name: "Save listing" }).first().click();
      await page.getByText("Basmati Rice 0 saved to your shortlist.").waitFor();
      await page.getByRole("button", { name: "Advanced filters" }).click();
      await page.getByLabel("Price information").selectOption("true");
      await Promise.all([
        page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/products" && new URL(r.url()).searchParams.get("has_price") === "true"),
        page.getByRole("button", { name: "Apply filters" }).click(),
      ]);
      await page.waitForFunction(() => location.search.includes("price=true"));
      assert(requests.some(r => r.path === "/products" && r.query.get("has_price") === "true"));
      await page.goto("http://localhost:3001/shortlist", { waitUntil: "domcontentloaded" });
      await page.getByText("Basmati Rice 0", { exact: true }).waitFor();
      await page.getByRole("article").filter({ hasText: "Basmati Rice 0" }).getByRole("checkbox", { name: "Compare" }).check();
      await page.getByRole("button", { name: /Compare selected/ }).click();
      await page.getByRole("region", { name: "Supplier comparison" }).waitFor();
      const downloadPromise = page.waitForEvent("download");
      await page.getByRole("button", { name: /Export Shortlist CSV/ }).click();
      assert.equal((await downloadPromise).suggestedFilename(), "agroverse-shortlist.csv");
      await page.getByRole("link", { name: "Create RFQ" }).click();
      await page.getByRole("heading", { name: "Create Bulk Agricultural RFQ" }).waitFor();
      assert(new URL(page.url()).searchParams.get("supplier"));
      assert.equal(errors.length, 0, errors.join("\n"));
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      assert.equal(overflow, false, "Horizontal page overflow at " + width);
      console.log("Finder smoke passed at " + width + "px");
      await context.close();
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
