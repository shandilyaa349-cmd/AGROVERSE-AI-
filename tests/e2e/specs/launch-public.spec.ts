import { test, expect } from "@playwright/test";

test("public guidance and launch-safe indexing work on mobile", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const robots = await request.get("/robots.txt");
  expect(await robots.text()).toContain("Disallow: /");
  await page.goto("/help");
  await expect(page.getByRole("heading", { name: "Help center" })).toBeVisible();
  await page.getByRole("searchbox", { name: "Search articles" }).fill("verification");
  await expect(page.getByRole("link", { name: /Submit company verification evidence/ })).toBeVisible();
  await page.getByRole("searchbox", { name: "Search articles" }).fill("zzunlistedcommodityzz");
  await expect(page.getByText("No matching guides")).toBeVisible();
  await page.getByRole("button", { name: "More", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "More from AGROVERSE" })).toBeVisible();
  await page.getByRole("button", { name: "Close more menu" }).click();
  await page.goto("/contact");
  await expect(page.getByRole("link", { name: "Sign in" }).first()).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
});
