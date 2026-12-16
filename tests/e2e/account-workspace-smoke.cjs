// Browser smoke tests with synthetic API fixtures. No real messages or external providers.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.ACCOUNT_TEST_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  const base = process.env.ACCOUNT_TEST_URL || "http://127.0.0.1:3001";
  try {
    for (const width of [390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      let draft = null, completed = false, name = "Fixture Buyer";
      const user = { id: "user-1", full_name: "Fixture User", email: "fixture@example.com", is_verified_email: false };
      const orgType = width === 768 ? "supplier" : width === 1440 ? "both" : "buyer";
      const org = { id: "org-1", name, org_type: orgType, country: "IN" };
      const profile = () => ({ business_name: name, country: "IN", commodities: completed ? ["rice"] : [], markets: [],
        verification_status: "unverified", moderation_status: "pending", can_edit: true, draft,
        completed_at: completed ? "2026-01-01T00:00:00Z" : null,
        completion_fields: { "Business name": true, Country: true, Commodities: completed } });
      const json = (route, data, status = 200) => route.fulfill({ status, contentType: "application/json",
        body: JSON.stringify(data), headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "fixture-access");
        localStorage.setItem("agroverse_refresh_token", "fixture-refresh");
      });
      await context.route("**/*", async route => {
        const req = route.request(), url = new URL(req.url());
        if (!url.pathname.startsWith("/api/")) return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        if (req.method() === "OPTIONS") return json(route, {});
        const path = url.pathname.replace(/^\/api\/v1/, "");
        if (path === "/auth/me") return json(route, { user, org, membership: { role: orgType === "supplier" ? "supplier" : "buyer", is_primary: true } });
        if (path === "/account-workspace/organization") return json(route, profile());
        if (path === "/account-workspace/onboarding") {
          const body = req.postDataJSON();
          if (url.searchParams.get("complete") === "true") { completed = true; draft = null; name = body.business_name; }
          else draft = body;
          return json(route, profile());
        }
        if (path === "/account-workspace/profile") { user.full_name = req.postDataJSON().full_name; return json(route, { full_name: user.full_name }); }
        if (path === "/api/ask/conversations") return json(route, [{ id: "chat-1", title: "Fixture research" }]);
        if (path === "/rfqs") {
          const items = url.searchParams.get("status") === "open" ? [{ id: "rfq-1", title: "Fixture rice RFQ", status: "open", is_demo: true }] : [];
          return json(route, { items, total: items.length });
        }
        if (path === "/quotes") return json(route, { items: [{ id: "quote-1", rfq_id: "rfq-1", rfq_title: "Fixture quotation", status: "submitted" }], total: 1 });
        if (path === "/orders") return json(route, [{ id: "order-1", buyer_org_id: "org-1", supplier_org_id: "other", order_number: "TEST-1", product_title: "Fixture rice", status: "agreed" }]);
        if (path === "/leads") return json(route, { items: [{ id: "lead-1", company_type: "supplier", target_title: "Fixture supplier", status: "shortlisted", target_url: "/shortlist" }], total: 1 });
        if (path === "/notifications") return json(route, [{ id: "notice-1", title: "Fixture notification", is_read: false }]);
        return json(route, []);
      });
      const page = await context.newPage();
      await page.goto(base + "/dashboard");
      await page.getByRole("heading", { name: "Welcome, Fixture" }).waitFor();
      await page.getByRole("heading", { name: orgType === "supplier" ? "Open marketplace RFQs" : "Active RFQs" }).waitFor();
      await page.getByText("Fixture rice RFQ").waitFor();
      await page.getByText("Fixture quotation").waitFor();
      await page.getByText("Fixture supplier").waitFor();
      if (orgType === "supplier" || orgType === "both") await page.getByRole("link", { name: "List a product" }).waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      if (width <= 900) {
        await page.getByRole("button", { name: "Workspace", exact: true }).click();
        await page.getByRole("dialog", { name: "Workspace navigation" }).waitFor();
        await page.keyboard.press("Escape");
      } else {
        await page.getByRole("button", { name: "Collapse sidebar" }).click();
        await page.getByRole("button", { name: "Expand sidebar" }).click();
      }
      await page.goto(base + "/onboarding");
      if (orgType === "both") await page.getByRole("button", { name: /Buyer \/ Importer/ }).click();
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByLabel("Business legal name").fill("Fixture Trade");
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("button", { name: "Save and exit" }).click();
      await page.goto(base + "/onboarding");
      await page.getByRole("heading", { name: "Commodities and markets" }).waitFor();
      await page.getByRole("checkbox", { name: /Rice/ }).first().check();
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("button", { name: "Complete setup" }).click();
      await page.getByRole("link", { name: "Open dashboard" }).waitFor();
      await page.goto(base + "/settings");
      await page.getByRole("heading", { name: "Account settings" }).waitFor();
      await page.getByLabel("Full name").fill("Updated Fixture");
      page.once("dialog", dialog => dialog.accept());
      await page.getByRole("button", { name: "Save profile" }).click();
      await page.getByText("Account profile saved.").waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await context.close();
      console.log(`Account workspace passed at ${width}px`);
    }
    const context = await browser.newContext();
    let signedIn = false;
    const user = { id: "fixture-user", full_name: "Fixture User", email: "fixture@example.com" };
    const org = { id: "fixture-org", name: "Fixture Buyer", org_type: "buyer", country: "IN" };
    const session = { user, org, membership: { role: "buyer", is_primary: true }, access_token: "fixture-access", refresh_token: "fixture-refresh" };
    const json = (route, data, status = 200) => route.fulfill({ status, contentType: "application/json",
      body: JSON.stringify(data), headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } });
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (!url.pathname.startsWith("/api/")) return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
      if (route.request().method() === "OPTIONS") return json(route, {});
      if (url.pathname.endsWith("/auth/login") || url.pathname.endsWith("/auth/register")) {
        signedIn = true; return json(route, session, url.pathname.endsWith("/register") ? 201 : 200);
      }
      if (signedIn && url.pathname.endsWith("/auth/me")) return json(route, session);
      if (signedIn && url.pathname.endsWith("/account-workspace/organization")) return json(route, {
        business_name: org.name, country: "IN", commodities: [], markets: [], can_edit: true, draft: null,
      });
      if (signedIn && (url.pathname.endsWith("/rfqs") || url.pathname.endsWith("/quotes") || url.pathname.endsWith("/leads")))
        return json(route, { items: [], total: 0 });
      if (signedIn) return json(route, []);
      if (url.pathname.endsWith("/auth/recovery/request")) return json(route, { message: "Fixture recovery requested" }, 202);
      if (url.pathname.endsWith("/auth/recovery/confirm")) return json(route, { status: "password_reset" });
      return json(route, { detail: "Expired fixture session" }, 401);
    });
    const page = await context.newPage();
    await page.goto(base + "/auth/login");
    await page.getByLabel("Password", { exact: true }).fill("FixturePassword");
    await page.getByRole("button", { name: "Show password" }).click();
    assert.equal(await page.getByLabel("Password", { exact: true }).getAttribute("type"), "text");
    await page.goto(base + "/auth/register");
    await page.getByRole("button", { name: "Show password" }).click();
    await page.goto(base + "/auth/recovery");
    await page.getByLabel("Account Email").fill("fixture@example.com");
    await page.getByRole("button", { name: "Send Recovery Instructions" }).click();
    await page.getByText("Fixture recovery requested").waitFor();
    await page.getByLabel("Recovery Token").fill("synthetic-token-123456789");
    await page.getByLabel("New Password").fill("FixturePassword");
    await page.getByRole("button", { name: "Confirm Password Reset" }).click();
    await page.getByText(/Password reset complete/).waitFor();
    await page.evaluate(() => { localStorage.setItem("agroverse_access_token", "expired"); localStorage.setItem("agroverse_refresh_token", "expired"); });
    await page.goto(base + "/settings");
    await page.getByRole("heading", { name: "Sign in to continue" }).waitFor();
    await page.goto(base + "/auth/login");
    await page.getByLabel("Work Email").fill("fixture@example.com");
    await page.getByLabel("Password", { exact: true }).fill("FixturePassword");
    await page.getByRole("button", { name: /Sign In/i, exact: true }).click();
    await page.waitForURL(/\/dashboard/);
    await page.goto(base + "/auth/register");
    await page.getByLabel("Organization Name").fill("Fixture Buyer");
    await page.getByLabel(/Country \(ISO-2\)/).selectOption("IN");
    await page.getByLabel("Your Full Name").fill("Fixture User");
    await page.getByLabel("Work Email").fill("fixture@example.com");
    await page.getByLabel(/Password \(minimum/).fill("FixturePassword");
    await page.getByRole("button", { name: "Create Account & Continue" }).click();
    await page.waitForURL(/\/onboarding/);
    await page.getByRole("heading", { name: "Set up your workspace" }).waitFor();
    await context.close();
    console.log("Authentication controls, recovery and expired session passed");
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
