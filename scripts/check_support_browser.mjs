// Browser-only synthetic fixtures. No live API or notification delivery.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "tests/e2e/package.json"));
const { chromium } = require("playwright");
const port = 3043, origin = "http://127.0.0.1:" + port;
await new Promise((resolve, reject) => {
  const s = net.createServer(); s.once("error", reject); s.listen(port, "127.0.0.1", () => s.close(resolve));
});
const server = spawn(process.execPath, [path.join(root, "frontend/node_modules/next/dist/bin/next"),
  "start", "-H", "127.0.0.1", "-p", String(port)], { cwd: path.join(root, "frontend"), stdio: "ignore",
  env: { ...process.env, ASK_QA_BUILD_DIR: ".next/support-qa-build", NEXT_TELEMETRY_DISABLED: "1" } });
let browser;
try {
  let ready = false;
  for (let i = 0; i < 120; i++) {
    if (server.exitCode !== null) throw new Error("Local Next server exited.");
    try { if ((await fetch(origin)).ok) { ready = true; break; } } catch {}
    await new Promise(r => setTimeout(r, 1000));
  }
  assert(ready, "Local Next server did not start.");
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const article = { slug: "create-rfq", title: "Create an RFQ", category: "RFQs and Quotations",
    body: "Open RFQs and enter the commodity and quantity.", state: "published", audience: "public",
    revision: 1, updated_at: "2026-12-16T00:00:00Z" };
  for (const width of [390, 768, 1440]) {
    for (const role of ["buyer", "admin"]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      await context.addInitScript(r => {
        localStorage.setItem("agroverse_access_token", "synthetic-" + r);
        localStorage.setItem("agroverse:theme", "light");
      }, role);
      let ticket = { id: "00000000-0000-4000-8000-000000000001", topic: "rfq", subject: "Synthetic RFQ question",
        message: "How do I update this RFQ?", status: "open", priority: "normal", reply: null, assigned_to: null,
        feedback_type: null, rating: null, first_response_at: null, resolved_at: null,
        created_at: "2026-12-16T00:00:00Z", updated_at: "2026-12-16T00:00:00Z", messages: [], attachments: [] };
      await context.route("**/*", async route => {
        const url = new URL(route.request().url());
        if (url.origin === origin) return route.continue();
        if (!["127.0.0.1", "localhost"].includes(url.hostname)) return route.abort();
        const headers = { "access-control-allow-origin": origin, "access-control-allow-methods": "GET,POST,PUT,PATCH,OPTIONS",
          "access-control-allow-headers": "authorization,content-type,x-request-id" };
        const method = route.request().method(), p = url.pathname;
        if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
        let json = [];
        if (p.endsWith("/auth/me")) json = { user: { id: "user", full_name: "Synthetic User", email: "test@example.invalid", is_active: true },
          org: { id: "org", name: "Synthetic Org", org_type: "buyer", country: "IN" }, membership: { role } };
        else if (p.endsWith("/admin/support/articles")) json = [article];
        else if (p.endsWith("/support/articles")) json = { categories: ["RFQs and Quotations"], items: [article] };
        else if (p.endsWith("/support/articles/create-rfq")) json = article;
        else if (p.endsWith("/support/assistant")) json = { answer: article.body, sources: [{ slug: article.slug, title: article.title }] };
        else if (p.endsWith("/support/onboarding")) json = { role: "buyer", steps: { profile: true } };
        else if (p.endsWith("/support/preferences")) json = { notifications_enabled: true };
        else if (p.endsWith("/admin/support/staff")) json = [{ id: "staff", name: "Synthetic Admin" }];
        else if (p.endsWith("/admin/support/analytics")) json = { total: 1, open: 1, overdue: 0, categories: { rfq: 1 },
          response_hours: null, resolution_hours: null, rating_count: 0, rating_average: null, article_votes: { helpful: 0, unhelpful: 0 } };
        else if (p.endsWith("/support/requests")) {
          if (method === "POST") { ticket = { ...ticket, ...route.request().postDataJSON() }; json = ticket; }
          else json = [ticket];
        } else if (p.includes("/support/requests/")) {
          if (p.endsWith("/resolve")) { ticket.status = "resolved"; json = { status: "resolved" }; }
          else if (method === "PATCH") { ticket = { ...ticket, ...route.request().postDataJSON() }; json = ticket; }
          else json = ticket;
        }
        return route.fulfill({ json, headers });
      });
      const page = await context.newPage();
      const errors = []; page.on("pageerror", e => errors.push(e.message));
      if (role === "buyer") {
        await page.goto(origin + "/help");
        await page.getByLabel("Your question").fill("How do I create an RFQ?");
        await page.getByRole("button", { name: "Ask support" }).click();
        await page.getByRole("link", { name: "Create an RFQ" }).first().waitFor();
        await page.getByRole("link", { name: "Create an RFQ" }).first().click();
        await page.getByRole("heading", { name: "Create an RFQ" }).waitFor();
        await page.goto(origin + "/contact");
        await page.getByLabel("Subject").fill("Synthetic RFQ question");
        await page.getByLabel("Description").fill("How do I update this RFQ?");
        await page.getByRole("button", { name: "Submit request" }).click();
        await page.getByRole("button", { name: "Mark resolved" }).click();
        await page.getByRole("button", { name: "Reopen request" }).waitFor();
      } else {
        await page.goto(origin + "/admin/support");
        await page.getByRole("button", { name: /Synthetic RFQ question/ }).first().click();
        await page.getByLabel("Internal note, staff only").waitFor();
        await page.getByRole("button", { name: "Analytics" }).click();
        await page.getByRole("heading", { name: "Aggregate support activity" }).waitFor();
        await page.getByRole("button", { name: "Knowledge base" }).click();
        await page.getByLabel("Article text").waitFor();
      }
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "Horizontal overflow");
      assert.deepEqual(errors, []);
      await context.close();
    }
  }
  console.log("Passed synthetic support browser flows at 390px, 768px and 1440px.");
} finally {
  await browser?.close(); server.kill();
}
