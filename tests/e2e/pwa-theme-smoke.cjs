// Verify the local PWA shell without accessing external services.
const { chromium } = require("@playwright/test");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.DESIGN_TEST_BROWSER ||
      "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true,
  });
  const context = await browser.newContext({ colorScheme: "light", reducedMotion: "reduce" });
  try {
    const page = await context.newPage();
    await page.goto(process.env.DESIGN_TEST_URL || "http://127.0.0.1:3001", { waitUntil: "networkidle" });
    await page.getByLabel("Appearance").selectOption("dark");
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
      if (!navigator.serviceWorker.controller) {
        await new Promise(resolve => navigator.serviceWorker.addEventListener("controllerchange", resolve, { once: true }));
      }
    });
    await context.setOffline(true);
    await page.goto((process.env.DESIGN_TEST_URL || "http://127.0.0.1:3001") + "/products");
    await page.getByRole("heading", { name: "You’re offline" }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark");
    await context.setOffline(false);
    await page.getByRole("link", { name: "Try again" }).click();
    await page.getByLabel("Appearance").waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark");
    console.log("PWA offline shell and saved dark theme passed");
  } finally { await context.close(); await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
