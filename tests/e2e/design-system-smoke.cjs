// Local visual and interaction checks. All API responses are synthetic.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const base = process.env.DESIGN_TEST_URL || "http://127.0.0.1:3001";
const output = path.resolve(__dirname, "../../artifacts/design-review");
const routes = ["/", "/products", "/ask", "/dashboard", "/rfqs", "/orders",
  "/trade-intelligence", "/settings"];
const additionalRoutes = ["/categories", "/buyers", "/suppliers", "/shortlist", "/verification",
  "/inquiries", "/notifications", "/onboarding", "/privacy", "/outreach"];
const widths = [375, 390, 768, 1024, 1440];
const user = { id: "fixture-user", full_name: "Fixture Buyer", email: "fixture@example.com" };
const org = { id: "fixture-org", name: "Fixture Trade", org_type: "buyer", country: "IN" };
const products = [
  { id: "rice", company_id: "fixture-company", organization_id: "fixture-org",
    title: "Basmati rice", category_slug: "rice", hs_code: "100630", origin_country: "IN",
    destination_markets: ["AE"], moq: 25, unit: "tonnes", availability_status: "seasonal",
    price_min_usd: 600, price_max_usd: 720, supplier_name: "Fixture supplier",
    supplier_verification_status: "unverified", moderation_status: "approved", is_demo: true },
  { id: "turmeric", company_id: "fixture-company", organization_id: "fixture-org",
    title: "Whole turmeric", category_slug: "spices", hs_code: "091030", origin_country: "IN",
    destination_markets: [], moq: 10, unit: "tonnes", availability_status: "in_stock",
    supplier_name: "Fixture supplier", supplier_verification_status: "unverified",
    moderation_status: "approved", is_demo: true },
];

async function main() {
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({
    executablePath: process.env.DESIGN_TEST_BROWSER ||
      "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  const metrics = [];
  try {
    for (const width of widths) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block" });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "fixture-access");
        localStorage.setItem("agroverse_refresh_token", "fixture-refresh");
      });
      const json = (route, value) => route.fulfill({ status: 200, contentType: "application/json",
        body: JSON.stringify(value), headers: { "access-control-allow-origin": "*",
          "access-control-allow-headers": "*" } });
      await context.route("**/*", async route => {
        const request = route.request(), url = new URL(request.url());
        if (!url.pathname.startsWith("/api/"))
          return ["localhost", "127.0.0.1"].includes(url.hostname) ? route.continue() : route.abort();
        if (request.method() === "OPTIONS") return json(route, {});
        const endpoint = url.pathname.replace(/^\/api\/v1/, "");
        if (endpoint === "/products") {
          const items = url.searchParams.get("include_demo") === "true" ? products : [];
          return json(route, { items, total: items.length, page: 1, page_size: 12, pages: 1 });
        }
        if (endpoint === "/auth/me") return json(route, { user, org, membership: { role: "buyer" } });
        if (endpoint === "/account-workspace/organization") return json(route, {
          business_name: org.name, country: "IN", commodities: [], markets: [], can_edit: true,
          verification_status: "unverified", completion_fields: { name: true, country: true },
          verification_documents: [],
        });
        if (endpoint === "/market-workspace") return json(route, {
          filters: { commodity: "basmati", hs: "100630", origin: "IN", destination: "AE", include_demo: false },
          rows: [], compliance: [], disclaimer: "Synthetic test data.",
        });
        if (endpoint === "/market-workspace/entries" || endpoint === "/agent-memory" ||
            endpoint === "/orders" || endpoint === "/notifications" ||
            (endpoint.startsWith("/trade-ai/") && !endpoint.endsWith("/status"))) return json(route, []);
        if (["/outreach/campaigns", "/outreach/drafts", "/outreach/replies"].includes(endpoint)) return json(route, []);
        if (endpoint === "/outreach/overview") return json(route, {
          prospects: 0, verified_contacts: 0, campaigns: 0, pending_approvals: 0,
          sent_messages: 0, unread_replies: 0, policy: "Synthetic test data",
        });
        if (endpoint === "/api/ask/conversations") return json(route, [{ id: "chat-1", title: "Fixture research" }]);
        if (endpoint.startsWith("/api/ask/")) {
          if (endpoint.includes("provider")) return json(route, null);
          return json(route, []);
        }
        if (endpoint.includes("/events"))
          return route.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
        return json(route, { items: [], total: 0, pages: 0 });
      });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", error => {
        errors.push(`${page.url()}: ${error.message}`);
        console.error("Browser error", page.url(), error.message);
      });
      for (const theme of ["light", "dark"]) {
        // All widths in light, plus mobile and desktop in dark.
        if (theme === "dark" && ![390, 1440].includes(width)) continue;
        for (const route of [...routes, ...([390, 1440].includes(width) ? additionalRoutes : [])]) {
          console.log(`Checking ${width}px ${theme} ${route}`);
          await page.goto(base + route, { waitUntil: "networkidle", timeout: 90000 });
          await page.getByLabel("Appearance").first().selectOption(theme);
          await page.waitForFunction(expected => document.documentElement.dataset.theme === expected, theme);
          const state = await page.evaluate(() => {
            const nav = performance.getEntriesByType("navigation")[0];
            return { width: document.documentElement.scrollWidth, viewport: innerWidth,
              heading: Boolean(document.querySelector("main h1")),
              background: getComputedStyle(document.body).backgroundColor,
              dom: Math.round(nav.domContentLoadedEventEnd), load: Math.round(nav.loadEventEnd) };
          });
          assert.ok(state.width <= state.viewport, `${route} overflows at ${width}: ${state.width}`);
          assert.ok(state.heading, `${route} has no main heading`);
          assert.equal(state.background, theme === "dark" ? "rgb(21, 28, 23)" : "rgb(247, 246, 241)");
          if (route === "/" && width === 1440 && theme === "light") metrics.push({ route, ...state });
          if ([390, 1440].includes(width) && ["/", "/products", "/ask", "/dashboard",
              "/rfqs", "/orders", "/trade-intelligence", "/settings"].includes(route)) {
            const name = route.slice(1) || "home";
            if (route === "/products") {
              await page.goto(base + "/products?include_demo=true", { waitUntil: "networkidle" });
              await page.getByRole("link", { name: "View Basmati rice" }).first().waitFor();
            }
            await page.screenshot({ path: path.join(output, `${name}-${width}-${theme}.png`) });
          }
        }
      }
      assert.deepEqual(errors, [], `Browser errors at ${width}px`);
      if (width === 1440) {
        await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
        await page.getByLabel("Appearance").first().selectOption("system");
        await page.waitForFunction(() => document.documentElement.dataset.theme === "dark");
        await page.reload({ waitUntil: "networkidle" });
        assert.equal(await page.getByLabel("Appearance").first().inputValue(), "system");
        await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
        await page.waitForFunction(() => document.documentElement.dataset.theme === "light");
        await page.getByLabel("Appearance").first().selectOption("dark");
        await page.reload({ waitUntil: "networkidle" });
        assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark");
      }
      if (width === 390) {
        await page.getByRole("button", { name: "Toggle navigation menu" }).click();
        await page.getByRole("navigation", { name: "Mobile navigation" }).waitFor();
        await page.keyboard.press("Escape");
        assert.equal(await page.getByRole("button", { name: "Toggle navigation menu" })
          .evaluate(element => element === document.activeElement), true);
      }
      await context.close();
      console.log(`Passed responsive theme checks at ${width}px`);
    }
    console.log("Local navigation metrics", JSON.stringify(metrics));
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
