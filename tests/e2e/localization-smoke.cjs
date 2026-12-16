// Browser-only checks with synthetic API responses.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const base = process.env.LOCALIZATION_TEST_URL || "http://127.0.0.1:3110";
  const browser = await chromium.launch({ args: ["--explicitly-allowed-ports=1"] });
  try {
    for (const width of [375, 390, 768, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, locale: "hi-IN" });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", error => errors.push(error.message));
      await page.route("**/api/v1/**", route => route.fulfill({
        json: { items: [], total: 0, page: 1, page_size: 20 },
        headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*",
          "access-control-allow-methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS" },
      }));
      await page.goto(base);
      await page.locator('html[lang="hi"]').waitFor();
      const picker = page.locator(".header-main .locale-picker select");
      await picker.selectOption("ar");
      await page.locator('html[lang="ar"][dir="rtl"]').waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `RTL overflow at ${width}`);
      await page.reload();
      await page.locator('html[lang="ar"][dir="rtl"]').waitFor();
      await page.goto(base + "/products?q=%D8%A3%D8%B1%D8%B2");
      await page.locator('html[lang="ar"][dir="rtl"]').waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `products overflow at ${width}`);
      await picker.selectOption("en");
      await page.locator('html[lang="en"][dir="ltr"]').waitFor();
      assert.deepEqual(errors, []);
      await context.close();
      console.log(`Passed language switching and RTL at ${width}px`);
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
