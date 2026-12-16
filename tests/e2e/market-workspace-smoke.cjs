// Responsive market workspace smoke test using synthetic, intercepted API responses.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.MARKET_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "local-test");
        localStorage.setItem("agroverse_refresh_token", "local-refresh");
      });
      let entries = [], jobStatus = "completed";
      const requests = [];
      const row = { id: "test", commodity: "Synthetic rice", hs_code: "100630", reporter: "IN", partner: "AE",
        flow: "export", year: 2024, quantity: 12, unit: "kg", value_usd: 100,
        source: "Synthetic fixture", source_id: "test", source_url: "https://example.org/test",
        dataset_id: "test", retrieved_at: "2026-01-01T00:00:00Z", is_demo: true };
      const scope = { commodity: "basmati", hs: "100630", origin: "IN", destination: "AE", include_demo: false };
      const view = { filters: scope, rows: [row], compliance: [{
        title: "Synthetic reference", jurisdiction: "India", note: "Test guidance",
        url: "https://example.org/test", checked_at: "2026-01-01", status: "manual_review",
      }], disclaimer: "Manual review required." };
      const json = (route, data, status = 200) => route.fulfill({
        status, contentType: "application/json", body: JSON.stringify(data),
        headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" },
      });
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) {
          return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        }
        const path = url.pathname.replace(/^\/api\/v1/, "");
        requests.push(path);
        if (req.method() === "OPTIONS") return json(route, {});
        if (path === "/auth/me") return json(route, {
          user: { id: "user", full_name: "Test Buyer", email: "buyer@example.com" },
          org: { id: "buyer", name: "Test Buyer", org_type: "buyer" }, membership: { role: "buyer" },
        });
        if (path === "/market-workspace") return json(route, view);
        if (path === "/market-workspace/entries") {
          if (req.method() === "POST") {
            const body = req.postDataJSON(), entry = { id: "entry-1", kind: body.kind, title: body.title,
              created_at: "2026-01-01T00:00:00Z", data: { ...view, research: body.job_id ? {
                job_id: body.job_id, answer: "Synthetic finding", citations: [], limitations: ["Synthetic test data"],
              } : undefined } };
            entries = [entry, ...entries]; return json(route, entry, 201);
          }
          return json(route, entries);
        }
        if (path === "/market-workspace/preview") return json(route, { status: "ok", count: 1 });
        if (path === "/api/ask/conversations") return json(route, { id: "conversation-1" }, 201);
        if (path === "/api/ask/conversations/conversation-1/messages") {
          return json(route, { job: { id: "job-1", mode: "research", status: jobStatus } }, 201);
        }
        if (path === "/api/ask/jobs/job-1") return json(route, { id: "job-1", mode: "research", status: jobStatus });
        if (path === "/market-workspace/research/job-1") return json(route, {
          job_id: "job-1", answer: "Synthetic finding", citations: [{ title: "Test source", url: "https://example.org/test" }],
          limitations: ["Synthetic test data"],
        });
        if (path.includes("/events")) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
        return json(route, []);
      });
      const page = await context.newPage();
      await page.goto((process.env.MARKET_TEST_URL || "http://127.0.0.1:3001") + "/trade-intelligence");
      await page.getByRole("heading", { name: "Agricultural market research" }).waitFor();
      await page.getByText("Synthetic fixture", { exact: true }).waitFor();
      await page.getByLabel("Origin country").selectOption("IN");
      await page.getByRole("button", { name: "Apply filters" }).click();
      await page.getByRole("button", { name: "Load free UN Comtrade preview" }).click();
      await page.getByText(/Public preview loaded/).waitFor();
      await page.getByLabel("Research question").fill("Review rice export requirements");
      await page.getByRole("button", { name: "Run research" }).click();
      await page.getByText("Synthetic finding", { exact: true }).waitFor();
      await page.getByLabel("Follow-up question").fill("What is missing?");
      await page.getByRole("button", { name: "Ask follow-up" }).click();
      await page.getByRole("button", { name: "Save research report" }).click();
      await page.getByText("Report saved to your organization.").waitFor();
      await page.getByRole("heading", { name: "Saved research interpretation" }).waitFor();
      await page.getByRole("button", { name: "PDF", exact: true }).waitFor();
      assert(requests.includes("/market-workspace/preview"));
      assert(requests.includes("/api/ask/conversations/conversation-1/messages"));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
      await context.close();
      console.log("Market workspace passed at " + width + "px");
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
