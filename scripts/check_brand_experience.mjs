// Local-only browser checks for the public brand experience.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { mkdir } from "node:fs/promises";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "tests", "e2e", "package.json"));
const { chromium } = require("playwright");
const port = 3042, origin = "http://127.0.0.1:" + port;
const build = process.env.BRAND_BUILD_DIR || ".next/brand-audit-20261216";
await new Promise((resolve, reject) => {
  const probe = net.createServer();
  probe.once("error", reject);
  probe.listen(port, "127.0.0.1", () => probe.close(resolve));
});
const server = spawn(process.execPath, [path.join(root, "frontend/node_modules/next/dist/bin/next"),
  "start", "-H", "127.0.0.1", "-p", String(port)], {
  cwd: path.join(root, "frontend"),
  env: { ...process.env, ASK_QA_BUILD_DIR: build, NEXT_TELEMETRY_DISABLED: "1" },
  stdio: "ignore",
});
let browser;
try {
  let ready = false;
  for (let n = 0; n < 90; n++) {
    if (server.exitCode !== null) throw new Error("Local Next server exited");
    try { if ((await fetch(origin)).ok) { ready = true; break; } } catch {}
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  assert(ready, "Local Next server did not start");
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const routes = ["/", "/features", "/solutions/buyers", "/solutions/suppliers",
    "/solutions/trade-intelligence", "/about", "/faq", "/contact", "/pricing", "/campaign-preview"];
  let checks = 0;
  for (const width of process.argv.includes("--capture-only") ? [390] : [390, 768, 1440]) {
    for (const theme of process.argv.includes("--capture-only") ? ["light"] : ["light", "dark"]) {
      const context = await browser.newContext({ viewport: { width, height: 850 }, deviceScaleFactor: 2 });
      await context.addInitScript(value => localStorage.setItem("agroverse:theme", value), theme);
      await context.route("**/*", async route => {
        const url = new URL(route.request().url());
        if (url.origin === origin) return route.continue();
        // The build uses a loopback API placeholder. Supply empty synthetic responses only.
        if (url.hostname === "127.0.0.1" || url.hostname === "localhost")
          return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } });
        return route.abort();
      });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", err => errors.push(err.message));
      for (const route of routes) {
        const response = await page.goto(origin + route, { waitUntil: "domcontentloaded" });
        assert(response?.ok(), route + " failed");
        await page.locator("main h1").first().waitFor();
        assert.equal(await page.locator("main h1").count(), 1, route + " needs one heading");
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
          route + " overflows at " + width);
        assert.equal(await page.locator(".header-brand svg").count(), 1, "Missing brand mark");
        const robots = await page.locator('meta[name="robots"]').getAttribute("content");
        assert(robots?.includes("noindex"), route + " must be noindex in staging");
        if (route === "/features") {
          const images = page.locator(".marketing-screen-image img");
          for (let index = 0; index < await images.count(); index++) {
            await images.nth(index).scrollIntoViewIfNeeded();
            await images.nth(index).evaluate(img => img.decode());
            assert(await images.nth(index).evaluate(img => img.naturalWidth > 0), "Product screenshot failed to load");
          }
        }
        checks++;
      }
      assert.deepEqual(errors, [], "Browser errors at " + width + " " + theme);
      if (width === 390 && theme === "light") {
        await page.goto(origin);
        await page.getByRole("button", { name: "More", exact: true }).click();
        await page.getByRole("dialog").getByRole("link", { name: "Buyer solutions" }).click();
        await page.waitForURL("**/solutions/buyers");
        if (process.argv.includes("--capture")) {
          const dir = path.join(root, "docs/brand/screens");
          await mkdir(dir, { recursive: true });
          for (const [name, route] of [["home", "/"], ["ask", "/ask"], ["marketplace", "/products?q=rice"]]) {
            // Capture the current interface with synthetic, browser-local fixtures.
            const fixture = await browser.newContext({ viewport: { width: 390, height: 850 }, deviceScaleFactor: 2 });
            await fixture.addInitScript(() => {
              localStorage.setItem("agroverse:theme", "light");
              localStorage.setItem("agroverse_access_token", "synthetic-browser-fixture");
            });
            await fixture.route("**/*", async intercepted => {
              const url = new URL(intercepted.request().url());
              if (url.origin === origin) return intercepted.continue();
              if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") return intercepted.abort();
              const headers = { "access-control-allow-origin": origin,
                "access-control-allow-methods": "GET, POST, OPTIONS",
                "access-control-allow-headers": "authorization, content-type, x-request-id" };
              if (intercepted.request().method() === "OPTIONS") return intercepted.fulfill({ status: 204, headers });
              const me = {
                user: { id: "fixture-user", email: "demo@example.invalid", full_name: "Demo Buyer", is_active: true, is_demo: true },
                org: { id: "fixture-org", name: "Demo Sourcing Team", slug: "demo", org_type: "buyer", country: "IN", is_demo: true },
                membership: { id: "fixture-member", user_id: "fixture-user", organization_id: "fixture-org", role: "buyer" },
              };
              const product = { id: "fixture-rice", company_id: "fixture-company", organization_id: "fixture-supplier",
                title: "Basmati rice", category_slug: "rice", hs_code: "100630", origin_country: "IN",
                destination_markets: ["AE"], moq: 25, unit: "tonnes", availability_status: "seasonal",
                moderation_status: "approved", is_demo: true, company_name: "Demo Rice Supplier" };
              const json = url.pathname.endsWith("/auth/me") ? me
                : url.pathname.endsWith("/products") ? { items: [product], total: 1, page: 1, page_size: 20 }
                : url.pathname.endsWith("/provider-status") ? { providers: [], ollama_available: false }
                : [];
              return intercepted.fulfill({ json, headers });
            });
            const preview = await fixture.newPage();
            await preview.goto(origin + route, { waitUntil: "networkidle" });
            if (name === "ask") await preview.getByText("What would you like to research?").waitFor();
            if (name === "marketplace") {
              await preview.getByRole("heading", { name: "Basmati rice" }).waitFor();
              await preview.locator("article.product-card").first().evaluate(element => {
                window.scrollTo(0, element.getBoundingClientRect().top + window.scrollY - 90);
              });
              await preview.waitForTimeout(300);
            }
            await preview.screenshot({ path: path.join(dir, name + "-390.png") });
            await fixture.close();
          }
        }
      }
      await context.close();
    }
  }
  console.log("Passed " + checks + " local route/theme/viewport checks and mobile navigation.");
} finally {
  await browser?.close();
  server.kill();
}
