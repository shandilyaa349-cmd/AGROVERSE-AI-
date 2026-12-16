// Local UI smoke test. All API responses are synthetic and intercepted.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const base = process.env.ENTERPRISE_TEST_URL || "http://127.0.0.1:3107";
  const browser = await chromium.launch({ args: ["--explicitly-allowed-ports=1"] });
  try {
    for (const width of [390, 768, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.addInitScript(() => localStorage.setItem("agroverse_access_token", "synthetic-token"));
      await page.route("**/api/v1/**", async route => {
        const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
        const data = path === "/auth/me" ? {
          user: { id: "user-1", full_name: "Synthetic Owner", email: "owner@example.test" },
          org: { id: "org-1", name: "Synthetic Trade", org_type: "buyer" }, membership: { role: "buyer" },
        } : path === "/workspace" ? {
          name: "Synthetic Trade", role: "owner", permissions: ["*"], plan: "free", counts: { active_rfqs: 2 },
          allowances: { seats: 1, research: 10 }, verification_status: "unverified", recent_activity: [],
        } : path === "/workspace/team" ? { total: 0, items: [] }
          : path === "/workspace/settings" ? { approval_rules: {}, ai_settings: {} }
          : path === "/workspace/roles" ? { owner: ["*"] }
          : path === "/workspace/shares" || path === "/workspace/audit" ? { total: 0, items: [] } : [];
        await route.fulfill({ status: 200, json: data, headers: {
          "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
        } });
      });
      await page.goto(`${base}/workspace`);
      await page.getByRole("heading", { name: "Synthetic Trade" }).waitFor();
      await page.getByRole("button", { name: "Team", exact: true }).click();
      await page.getByRole("heading", { name: "Invite a member" }).waitFor();
      await page.getByRole("button", { name: "Settings", exact: true }).click();
      await page.getByRole("heading", { name: "Roles and permissions" }).waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, `overflow at ${width}px`);
      assert.deepEqual(errors, []);
      await page.close();
      console.log(`Passed workspace UI at ${width}px`);
    }
  } finally { await browser.close(); }
}
main().catch(e => { console.error(e); process.exitCode = 1; });
