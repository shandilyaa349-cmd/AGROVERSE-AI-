// Automated accessibility checks against the local app with synthetic API data.
const { chromium } = require("@playwright/test");
const path = require("node:path");
const axe = path.resolve(__dirname, "../../frontend/node_modules/axe-core/axe.min.js");
const base = process.env.DESIGN_TEST_URL || "http://127.0.0.1:3001";

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.DESIGN_TEST_BROWSER ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 900 }, serviceWorkers: "block" });
  await context.addInitScript(() => {
    localStorage.setItem("agroverse_access_token", "fixture-access");
    localStorage.setItem("agroverse_refresh_token", "fixture-refresh");
  });
  await context.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/"))
      return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
    const endpoint = url.pathname.replace(/^\/api\/v1/, "");
    let data = { items: [], total: 0, pages: 1 };
    if (endpoint === "/auth/me") data = {
      user: { id: "fixture-user", full_name: "Fixture Buyer", email: "fixture@example.com" },
      org: { id: "fixture-org", name: "Fixture Trade", org_type: "buyer", country: "IN" },
      membership: { role: "buyer" },
    };
    else if (endpoint === "/market-workspace") data = {
      filters: { commodity: "basmati", hs: "100630", origin: "IN", destination: "AE", include_demo: false },
      rows: [], compliance: [], disclaimer: "Fixture",
    };
    else if (endpoint === "/account-workspace/organization") data = {
      business_name: "Fixture Trade", country: "IN", commodities: [], markets: [], can_edit: true,
      verification_status: "unverified", completion_fields: { name: true }, verification_documents: [],
    };
    else if (endpoint.startsWith("/trade-ai/") && !endpoint.endsWith("/status")) data = [];
    else if (endpoint.includes("/provider") && endpoint.startsWith("/api/ask/")) data = null;
    else if (endpoint.startsWith("/api/ask/") || ["/orders", "/notifications", "/agent-memory",
      "/market-workspace/entries"].includes(endpoint)) data = [];
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(data),
      headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } });
  });
  try {
    const page = await context.newPage();
    page.on("pageerror", error => console.error("Browser error", page.url(), error.message));
    let failures = 0;
    for (const theme of ["light", "dark"]) {
      for (const route of ["/", "/products", "/ask", "/dashboard", "/rfqs", "/orders",
          "/trade-intelligence", "/settings"]) {
        console.log("Scanning", theme, route);
        await page.goto(base + route, { waitUntil: "networkidle", timeout: 90000 });
        await page.getByLabel("Appearance").first().selectOption(theme);
        await page.waitForFunction(expected => document.documentElement.dataset.theme === expected, theme);
        await page.addScriptTag({ path: axe });
        const violations = await page.evaluate(async () => {
          const result = await window.axe.run(document, { runOnly: {
            type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
          } });
          return result.violations.map(v => ({ id: v.id, targets: v.nodes.map(n => n.target) }));
        });
        if (violations.length) { failures += violations.length; console.log(theme, route, JSON.stringify(violations)); }
      }
    }
    console.log(`Accessibility scan completed with ${failures} rule violations`);
    if (failures) process.exitCode = 1;
  } finally { await context.close(); await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
