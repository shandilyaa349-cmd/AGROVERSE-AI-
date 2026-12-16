// Responsive workflow smoke test with synthetic, intercepted API responses.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.TRADE_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      let draft = null, published = false, accepted = false;
      const requests = [], errors = [];
      const rfq = { id: "rfq-1", buyer_org_id: "buyer", title: "Bulk wheat requirement",
        category_slug: "grains", hs_code: "1001", description: "Milling wheat", quantity: 100,
        unit: "mt", destination_country: "AE", incoterm: "FOB", status: "quoted",
        is_public_to_suppliers: true, is_demo: false, created_at: "2026-12-01T10:00:00Z" };
      const quote = { id: "quote-1", rfq_id: rfq.id, supplier_org_id: "supplier",
        supplier_company_name: "Test supplier", unit_price: 235, currency: "EUR",
        quantity_offered: 100, unit: "mt", moq_offered: 20, incoterm: "FOB",
        lead_time_days: 14, valid_until: "2099-12-31", specifications: "Milling grade",
        revision: 1, status: "submitted", is_demo: false };
      const order = { id: "order-1", order_number: "AGV-TEST", rfq_id: rfq.id,
        buyer_org_id: "buyer", supplier_org_id: "supplier", product_title: rfq.title,
        category_slug: "grains", quantity: 100, unit: "mt", currency: "EUR",
        agreed_unit_price: 235, agreed_total: 23500, incoterm: "FOB", status: "docs_pending",
        created_at: rfq.created_at, status_history: [{ status: "docs_pending", at: rfq.created_at }],
        shipment_statuses: [] };
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "local-test");
        localStorage.setItem("agroverse_refresh_token", "local-refresh");
      });
      const json = (route, data, status = 200) => route.fulfill({
        status, contentType: "application/json", body: JSON.stringify(data),
        headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" },
      });
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) {
          return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        }
        const path = url.pathname.replace(/^\/api\/v1/, ""), method = req.method();
        if (method === "OPTIONS") return json(route, {});
        requests.push({ path, method, body: method === "POST" || method === "PATCH" ? req.postDataJSON() : null });
        if (path === "/auth/me") return json(route, {
          user: { id: "user", full_name: "Test Buyer", email: "buyer@example.com" },
          org: { id: "buyer", name: "Test Buyer", org_type: "buyer" }, membership: { role: "buyer" },
        });
        if (path === "/rfq-assistance/description") return json(route, {
          description: "Please confirm milling wheat grade.", provider: "template",
        });
        if (path === "/rfq-drafts") {
          if (method === "POST") { draft = { id: "draft-1", data: req.postDataJSON() }; return json(route, draft, 201); }
          return json(route, draft ? [draft] : []);
        }
        if (path === "/rfq-drafts/draft-1" && method === "PATCH") {
          draft.data = req.postDataJSON(); return json(route, draft);
        }
        if (path === "/rfq-drafts/draft-1/publish") { published = req.postDataJSON().confirmed; draft = null; return json(route, rfq); }
        if (path === "/rfqs/rfq-1") return json(route, rfq);
        if (path === "/rfqs/rfq-1/quotes") return json(route, [{ ...quote, status: accepted ? "accepted" : "submitted" }]);
        if (path === "/quotes/quote-1" && method === "PATCH") {
          accepted = req.postDataJSON().confirmed; return json(route, { ...quote, status: "accepted" });
        }
        if (path === "/orders/order-1") return json(route, order);
        if (path === "/inquiries" && method === "POST") return json(route, { id: "thread-1" }, 201);
        if (path === "/rfqs") return json(route, { items: [], total: 0, page: 1, page_size: 20 });
        return json(route, []);
      });
      const page = await context.newPage();
      page.on("pageerror", e => errors.push(e.message));
      const base = process.env.TRADE_TEST_URL || "http://127.0.0.1:3107";
      await page.goto(base + "/rfqs?compose=1");
      await page.getByLabel("RFQ title").fill(rfq.title);
      await page.getByLabel("Commodity category").selectOption("grains");
      await page.getByRole("textbox", { name: "HS Code", exact: true }).fill("1001");
      await page.getByRole("button", { name: "Suggest RFQ description" }).click();
      await page.getByText("Template suggestion added. Review and edit before publishing.").waitFor();
      await page.getByLabel("Specifications", { exact: true }).fill("Milling wheat");
      await page.getByRole("button", { name: "Save draft" }).click();
      await page.getByText("Draft saved to your organization.").waitFor();
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByLabel("Quantity", { exact: true }).fill("100");
      await page.locator(".rfq-wizard").getByLabel("Destination country").selectOption("AE");
      await page.getByLabel("Delivery date").fill("2099-12-31");
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByLabel("I have reviewed these terms").check();
      await page.getByRole("button", { name: "Publish RFQ" }).click();
      await page.getByText("Agricultural RFQ published.").waitFor();
      assert.equal(published, true);
      await page.goto(base + "/rfqs/rfq-1");
      await page.getByText("Comparison summary").waitFor();
      await page.getByText("Milling grade", { exact: true }).first().waitFor();
      page.once("dialog", dialog => dialog.accept());
      await page.getByRole("button", { name: "Accept", exact: true }).first().click();
      await page.getByText("Quote updated to accepted.").waitFor();
      assert.equal(accepted, true);
      await page.goto(base + "/orders/order-1");
      await page.getByText("Order status history").waitFor();
      await page.getByRole("link", { name: "Message counterparty" }).click();
      await page.getByLabel("Message", { exact: true }).fill("Please confirm documents.");
      await page.getByRole("button", { name: "Send private message" }).click();
      await page.waitForURL("**/inquiries?thread=thread-1");
      assert(requests.some(r => r.path === "/inquiries" && r.method === "POST" && r.body?.order_id === "order-1"));
      assert.deepEqual(errors, []);
      await context.close();
      console.log("Trade workflow passed at " + width + "px");
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
