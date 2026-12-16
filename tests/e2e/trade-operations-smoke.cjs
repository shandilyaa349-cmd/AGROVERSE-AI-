const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

const base = process.env.TRADE_OPS_TEST_URL || "http://localhost:3111";
const browserPath = process.env.TRADE_OPS_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const id = "11111111-1111-4111-8111-111111111111";

async function main() {
  const browser = await chromium.launch({ executablePath: browserPath, headless: true });
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "test-access");
        localStorage.setItem("agroverse_refresh_token", "test-refresh");
      });
      const shipment = { id, order_id: "order-1", commodity: "Synthetic basmati rice", quantity: "40", unit: "MT",
        origin: "IN", destination: "AE", transport_mode: "sea", incoterm: "FOB", status: "planned",
        estimated_arrival: "2027-01-01", is_demo: true, simulation_enabled: true, documents_visible: true,
        events: [{ id: "event-1", status: "planned", source: "manual", occurred_at: "2026-12-16T10:00:00Z", actor_id: "user" }],
        documents: [], issues: [], costs: [], guidance: [], checklist: [{ kind: "commercial_invoice", requirement: "conditional", note: "Review" }] };
      const errors = [], calls = [];
      const json = (route, value, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(value) });
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        const path = url.pathname.replace(/^\/api\/v1/, ""); calls.push(path);
        if (path === "/auth/me") return json(route, { user: { id: "user", full_name: "Test Buyer", email: "test@example.com" },
          org: { id: "org", name: "Test Org", org_type: "both" }, membership: { role: "buyer" } });
        if (path === "/trade-operations/overview") return json(route, { active: 1, overdue: 0, pending_required_documents: 0,
          upcoming: [shipment], recent: shipment.events, checked_at: "2026-12-16", delivery_performance: { with_both_dates: 0, arrived_by_estimate: 0 }, own_cost_totals: [] });
        if (path === "/trade-operations/shipments") return json(route, { items: [shipment], total: 1 });
        if (path === "/trade-operations/shipments/" + id) return json(route, shipment);
        if (path.endsWith("/events") && req.method() === "POST") {
          const body = req.postDataJSON(); shipment.status = body.status;
          shipment.events.push({ id: "event-2", status: body.status, source: "manual", occurred_at: "2026-12-16T11:00:00Z", actor_id: "user" });
          return json(route, shipment.events[1]);
        }
        if (path === "/orders") return json(route, [{ id: "order-1", order_number: "TEST-1", product_title: shipment.commodity, quantity: "100", unit: "MT", status: "agreed" }]);
        return json(route, []);
      });
      const page = await context.newPage(); page.on("pageerror", e => errors.push(e.message));
      await page.goto(base + "/trade-operations", { waitUntil: "domcontentloaded" });
      await page.getByRole("heading", { name: "Trade operations", exact: true }).waitFor();
      await page.getByText("Upcoming arrivals", { exact: true }).waitFor();
      await page.getByRole("button", { name: "Create shipment" }).click();
      await page.getByLabel("Agreed order").waitFor();
      await page.getByRole("button", { name: "Close", exact: true }).click();
      await page.getByRole("link", { name: /Synthetic basmati rice/ }).first().click();
      await page.getByRole("heading", { name: "Shipment timeline" }).waitFor();
      await page.getByRole("button", { name: "Record milestone" }).click();
      await page.getByText("Milestone recorded.", { exact: true }).waitFor();
      assert(calls.some(p => p.endsWith("/events")));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, "Overflow at " + width);
      assert.deepEqual(errors, []);
      console.log("Trade operations mock browser smoke passed at " + width + "px");
      await context.close();
    }
  } finally { await browser.close(); }
}
main().catch(e => { console.error(e); process.exitCode = 1; });
