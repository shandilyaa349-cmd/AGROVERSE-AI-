// Local UI checks using synthetic API responses only.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.ADMIN_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  const base = process.env.ADMIN_TEST_URL || "http://127.0.0.1:3027";
  const at = "2026-12-10T12:00:00Z";
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 }, serviceWorkers: "block" });
      await context.addInitScript(() => localStorage.setItem("agroverse_access_token", "synthetic-token"));
      let acknowledged = false;
      const json = (route, body) => route.fulfill({ status: 200, contentType: "application/json",
        headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" }, body: JSON.stringify(body) });
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) return url.hostname === "127.0.0.1" ? route.continue() : route.abort();
        if (req.method() === "OPTIONS") return json(route, {});
        const path = url.pathname.replace(/^\/api\/v1/, "");
        if (path === "/auth/me") return json(route, { user: { id: "admin", full_name: "Reviewer", email: "review@example.org" },
          org: { id: "org", name: "Synthetic", org_type: "buyer" }, membership: { role: "admin" } });
        if (path === "/admin/moderation/queue") return json(route, { page: 1, has_more: false });
        if (path === "/admin/audit-logs" || path === "/verifications/connectors/status") return json(route, []);
        if (path.endsWith("/refresh-alerts")) return json(route, {});
        if (path.endsWith("/alerts/alert-1/acknowledge")) {
          const data = req.postDataJSON();
          assert.equal(data.confirmed, true); assert.equal(data.reason, "Reviewed alert");
          acknowledged = true; return json(route, { status: "acknowledged" });
        }
        if (path.endsWith("/overview")) return json(route, { checked_at: at, range: { start: "2026-11-11", end: "2026-12-10" },
          totals: { users: 2, listings: 1, organizations: [] }, trends: { registrations: [{ date: "2026-12-10", count: 2 }] },
          commodities: [], countries: [], consented_events: [], jobs: [], usage: [],
          health: { checked_at: at, api: "available", database: "available", storage: "available", local_model: "disabled",
            queue: { queued: 0, running: 0 }, integrations: [] },
          alerts: [{ id: "alert-1", component: "research", severity: "warning", summary: "Synthetic failed jobs", occurrences: 1,
            acknowledged_at: acknowledged ? at : null }] });
        if (path.endsWith("/jobs")) return json(route, { total: 1, page: 1, size: 25, items: [{ id: "job-1", status: "failed",
          provider: "fallback", attempts: 1, created_at: at, history: [] }] });
        if (path.startsWith("/admin/operations/")) return json(route, { total: 0, page: 1, size: 25, items: [] });
        return json(route, {});
      });
      const page = await context.newPage();
      await page.goto(base + "/admin");
      await page.getByRole("heading", { name: "Admin overview" }).waitFor();
      await page.getByText("Synthetic failed jobs").waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `overflow ${width}`);
      await page.getByRole("button", { name: "View details" }).click();
      await page.getByText("failed · job-1").waitFor();
      assert.equal(await page.getByLabel("Job status").inputValue(), "failed");
      await page.getByRole("button", { name: "Overview" }).click();
      await page.getByText("Synthetic failed jobs").waitFor();
      await page.getByRole("button", { name: "Acknowledge", exact: true }).click();
      await page.getByLabel("Reason for audit history").fill("Reviewed alert");
      await page.getByRole("button", { name: "Confirm", exact: true }).click();
      await page.getByText(/Acknowledged /).waitFor();
      assert.equal(acknowledged, true);
      await page.getByRole("button", { name: "Research jobs" }).click();
      await page.getByText("failed · job-1").waitFor();
      await page.getByRole("button", { name: "Audit history" }).click();
      await page.getByText("No matching records").waitFor();
      await context.close();
      process.stdout.write(`PASS ${width}px admin overview, alert and audit navigation\n`);
    }
  } finally { await browser.close(); }
}
main().catch(error => { process.stderr.write(error.stack + "\n"); process.exitCode = 1; });
