// Browser checks against the disposable local QA servers only.
const { chromium, expect } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  assert.ok(process.env.ASK_QA_TOKEN);
  const browser = await chromium.launch({ executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" });
  try {
    for (const width of [390, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block" });
      await context.addInitScript(token => localStorage.setItem("agroverse_access_token", token), process.env.ASK_QA_TOKEN);
      await context.route("**/*", route => {
        const host = new URL(route.request().url()).hostname;
        return ["127.0.0.1", "localhost"].includes(host) ? route.continue() : route.abort();
      });
      const page = await context.newPage();
      await page.goto("http://127.0.0.1:3004/ask", { waitUntil: "domcontentloaded", timeout: 90000 });
      await page.locator('input[type="file"]').first().setInputFiles({ name: `synthetic-rice-${width}.txt`,
        mimeType: "text/plain", buffer: Buffer.from("Synthetic Indian basmati rice shipment: 100 tonnes to UAE.") });
      await page.getByText(`synthetic-rice-${width}.txt`, { exact: false }).first().waitFor();
      await page.getByText("Workspace tools", { exact: true }).click();
      await page.getByRole("button", { name: "Memory & documents" }).click();
      const toggle = page.getByRole("checkbox", { name: "Use saved memories in ASK" });
      await toggle.waitFor();
      await toggle.click();
      await expect(toggle).not.toBeChecked();
      await toggle.click();
      await expect(toggle).toBeChecked();
      const article = page.locator("article").filter({ hasText: `synthetic-rice-${width}.txt` });
      await article.getByRole("button", { name: "Inspect" }).click();
      await page.getByText("100 tonnes", { exact: false }).first().waitFor();
      await page.getByRole("button", { name: "Close chunk inspector" }).click();
      page.once("dialog", dialog => dialog.accept());
      await article.getByRole("button", { name: "Delete" }).click();
      await article.waitFor({ state: "detached" });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false);
      await context.close();
    }
    console.log("ASK knowledge browser checks passed at 390 and 1440px");
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
