// Local UI checks with synthetic API responses only.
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
        localStorage.setItem("agroverse_access_token", "synthetic-token");
        localStorage.setItem("agroverse_refresh_token", "synthetic-refresh");
      });
      let decision;
      const company = { id: "company-1", organization_id: "org-1", display_name: "Synthetic Rice Co",
        company_type: "buyer", country: "IN", primary_categories: ["rice"], export_markets: [],
        verification_status: "verified", moderation_status: "approved", is_demo: true, show_public_rfqs: true,
        verification_claims: [{ type: "APEDA_ERCMC", scope: "APEDA registration", status: "verified", checked_at: "2026-12-01T00:00:00Z" }] };
      const record = { id: "verification-1", verification_type: "APEDA_ERCMC", identifier_value: "SYNTHETIC",
        source_name: "Synthetic source", verification_scope: "APEDA registration", status: "pending" };
      const json = (route, value, status = 200) => route.fulfill({ status, contentType: "application/json",
        headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" }, body: JSON.stringify(value) });
      await context.route("**/*", async route => {
        const request = route.request(), url = new URL(request.url());
        if (!url.pathname.startsWith("/api/")) return url.hostname === "127.0.0.1" ? route.continue() : route.abort();
        if (request.method() === "OPTIONS") return json(route, {});
        const path = url.pathname.replace(/^\/api\/v1/, "");
        if (path === "/auth/me") return json(route, { user: { id: "user", full_name: "Reviewer", email: "review@example.org" },
          org: { id: "org", name: "Synthetic", org_type: "buyer" }, membership: { role: "admin" } });
        if (path === "/companies/company-1") return json(route, company);
        if (path === "/companies/company-1/public-rfqs") return json(route, { total: 1, items: [{ id: "rfq-1", title: "Synthetic rice request", quantity: 100, unit: "mt", destination_country: "AE", status: "open", is_demo: true }] });
        if (path === "/products") return json(route, { total: 0, items: [] });
        if (path === "/admin/moderation/queue") return json(route, { verifications: [record], quality_reviews: [{ id: "case-1", target_type: "company", target_id: "company-1", target_name: company.display_name, reason: "Possible duplicate", status: "pending", created_at: "2026-12-01T00:00:00Z" }] });
        if (path === "/admin/audit-logs" || path === "/verifications/connectors/status" || path.endsWith("/evidence")) return json(route, []);
        if (path === "/verifications") return json(route, { items: [record] });
        if (path === "/admin/moderation/verifications/verification-1" && request.method() === "POST") {
          decision = request.postDataJSON(); return json(route, { status: decision.status });
        }
        return json(route, {});
      });
      const page = await context.newPage();
      const base = process.env.MARKET_TEST_URL || "http://127.0.0.1:3019";
      await page.goto(base + "/companies/company-1");
      await page.getByText("Synthetic rice request").waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `profile overflow ${width}`);
      await page.goto(base + "/admin");
      await page.getByText("Marketplace quality reviews").waitFor();
      await page.getByPlaceholder("Describe the evidence checked").fill("Synthetic evidence reviewed");
      await page.getByRole("button", { name: "Request clarification" }).first().click();
      await page.waitForFunction(() => true);
      await page.getByText("Verification marked needs_clarification.").waitFor();
      assert.equal(decision.status, "needs_clarification");
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `review overflow ${width}`);
      await page.goto(base + "/verification");
      try {
        await page.getByRole("heading", { name: "Submitted Verification Records" }).waitFor({ timeout: 10000 });
      } catch (error) {
        process.stderr.write((await page.locator("body").innerText()).slice(0, 1800) + "\n");
        throw error;
      }
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `verification overflow ${width}`);
      await context.close();
      process.stdout.write(`PASS ${width}px profile, review and verification\n`);
    }
  } finally { await browser.close(); }
}
main().catch(error => { process.stderr.write(error.stack + "\n"); process.exitCode = 1; });
