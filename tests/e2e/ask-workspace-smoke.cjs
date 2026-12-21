// Local UI smoke test. All API responses are synthetic and intercepted.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.ASK_TEST_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: true,
  });
  try {
    for (const width of [375, 390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      const conversations = [];
      const messages = [];
      let job = null;
      let submissions = 0;
      let retried = false;
      const json = (route, data, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(data) });
      await context.addInitScript(() => {
        localStorage.setItem("agroverse_access_token", "local-test-token");
        localStorage.setItem("agroverse_refresh_token", "local-test-refresh");
      });
      await context.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (!url.pathname.startsWith("/api/")) {
          if (!["localhost", "127.0.0.1"].includes(url.hostname)) return route.abort();
          return route.continue();
        }
        const path = url.pathname;
        const method = request.method();
        if (path.endsWith("/ai-providers")) return json(route, { can_manage: false, providers: [], cloud_inference_enabled: false });
        if (path.endsWith("/ai-routing/policy")) return json(route, { config: { local_only: true, allowed_providers: [], fallbacks: [], custom_order: [] } });
        if (path.endsWith("/ai-routing/preview")) return json(route, { reason: "Synthetic local routing" });
        if (path.endsWith("/auth/me")) return json(route, {
          user: { id: "user-1", full_name: "Test Buyer", email: "buyer@example.test" },
          org: { id: "org-1", name: "Test Org", org_type: "buyer" },
          membership: { role: "buyer" }, quota: null,
        });
        if (path === "/api/ask/conversations") {
          if (method === "POST") {
            const conv = { id: "conv-1", ...request.postDataJSON(), created_at: "2026-01-01T00:00:00Z" };
            conversations.unshift(conv);
            return json(route, conv, 201);
          }
          return json(route, conversations);
        }
        if (path === "/api/ask/conversations/conv-1/messages") {
          if (method === "POST") {
            submissions++;
            const message = { id: `msg-${submissions}`, conversation_id: "conv-1", role: "user",
              content: request.postDataJSON().content, job_id: `job-${submissions}` };
            messages.push(message);
            job = { id: message.job_id, conversation_id: "conv-1", status: "running", mode: "auto",
              created_at: new Date().toISOString() };
            return json(route, { message, job }, 201);
          }
          return json(route, messages);
        }
        if (/\/jobs\/[^/]+\/cancel$/.test(path)) {
          job.status = "cancelled";
          return json(route, job);
        }
        if (/\/jobs\/[^/]+\/retry$/.test(path)) {
          job.status = "running";
          retried = true;
          return json(route, job);
        }
        if (/\/jobs\/[^/]+\/events$/.test(path)) return route.fulfill({
          status: 200, contentType: "text/event-stream",
          body: (retried ? 'id: 1\nevent: failed\ndata: {"seq":1,"event_type":"failed","payload_json":{}}\n\n' : "") +
            'id: 2\nevent: tool_start\ndata: {"seq":2,"event_type":"tool_start","payload_json":{"phase":"validating"}}\n\n',
        });
        if (/\/jobs\/[^/]+\/results$/.test(path)) return json(route, { job, answer_markdown: "Test result" });
        if (/\/jobs\/[^/]+$/.test(path)) return json(route, job);
        if (path === "/api/ask/documents" && method === "POST") return json(route, { detail: "Test upload unavailable" }, 503);
        if (path.endsWith("/providers/status")) return json(route, { ollama: { available: false }, local_runtime: {} });
        return json(route, []);
      });
      const page = await context.newPage();
      page.on("pageerror", (error) => console.error("Page error", error));
      await page.goto(`${process.env.ASK_TEST_FRONTEND_URL || "http://localhost:3001"}/ask`, { waitUntil: "domcontentloaded" });
      const composer = page.getByRole("textbox", { name: "Research question" });
      await composer.waitFor({ timeout: 30000 });
      if (process.env.ASK_TEST_SCREENSHOT_DIR) {
        fs.mkdirSync(process.env.ASK_TEST_SCREENSHOT_DIR, { recursive: true });
        await page.screenshot({ path: path.join(process.env.ASK_TEST_SCREENSHOT_DIR, `ask-${width}.png`) });
      }
      assert.equal(await page.getByLabel("Research mode").inputValue(), "auto");
      if (width <= 900) {
        await page.getByRole("button", { name: "Open conversation sidebar" }).click();
        await page.getByRole("searchbox", { name: "Search conversations and saved research" }).fill("rice");
        await page.keyboard.press("Escape");
        assert.equal(await page.getByRole("dialog", { name: "Conversation sidebar" }).count(), 0);
      } else {
        await page.getByRole("button", { name: "Collapse sidebar" }).click();
        await page.getByRole("button", { name: "Expand sidebar" }).click();
      }
      await page.locator('input[type="file"]').first().setInputFiles({
        name: "bad.exe", mimeType: "application/octet-stream", buffer: Buffer.from("test"),
      });
      await page.getByRole("alert").filter({ hasText: "Choose a non-empty" }).waitFor();
      await page.locator('input[type="file"]').first().setInputFiles({
        name: "supplier.txt", mimeType: "text/plain", buffer: Buffer.from("Synthetic supplier document"),
      });
      await page.getByRole("alert").filter({ hasText: "Test upload unavailable" }).waitFor();
      await page.getByRole("button", { name: "Find UAE buyers for Indian basmati rice." }).click();
      await composer.press("Shift+Enter");
      assert.match(await composer.inputValue(), /\n/);
      await composer.press("Enter");
      await page.getByText("Research · Validating").waitFor({ timeout: 15000 }).catch(async (error) => {
        console.error("Workspace state", (await page.locator("body").innerText()).slice(-5000), { submissions, job });
        throw error;
      });
      assert.equal(submissions, 1);
      await page.waitForFunction(() => location.search.includes("conv=conv-1"));
      await page.reload({ waitUntil: "commit", timeout: 60000 });
      await page.getByText("Research · Validating").waitFor({ timeout: 15000 }).catch(async (error) => {
        console.error("Restored workspace", page.url(), (await page.locator("body").innerText()).slice(-5000), { submissions, job });
        throw error;
      });
      job.status = "completed";
      messages.push({ id: "reply-1", conversation_id: "conv-1", role: "assistant", job_id: job.id,
        content: "Summary of the test.\n\n### Findings\n| Item | Evidence |\n| --- | --- |\n| Rice | Document [1] |",
        citations_json: [{ title: "Supplier document", source_type: "uploaded_document", document_id: "doc-1", citation_numbers: [1] }] });
      await page.getByText("Research · Completed").waitFor({ timeout: 15000 });
      await page.getByRole("button", { name: "Inspect Supplier document citation 1" }).waitFor();
      await composer.fill("What are their prices?");
      await composer.press("Enter");
      await page.waitForFunction(() => location.search.includes("conv=conv-1"));
      await page.getByText("Research · Validating").waitFor({ timeout: 15000 });
      assert.equal(submissions, 2);
      await page.getByRole("button", { name: "Stop research" }).click();
      await page.getByText("Research · Cancelled").waitFor();
      await page.getByRole("button", { name: "Retry", exact: true }).click();
      await page.getByText("Research · Validating").waitFor();
      assert.equal(retried, true);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      assert.equal(overflow, false, `Horizontal overflow at ${width}px`);
      await context.close();
      console.log(`ASK workspace passed at ${width}px`);
    }
  } finally {
    await browser.close();
  }
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
