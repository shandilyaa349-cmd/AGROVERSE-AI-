import { test, expect } from "@playwright/test";
import { uniqueEmail } from "../helpers/api";

test("mobile buyer registration and first-use setup", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/auth/register");
  await page.getByRole("button", { name: /Buyer \/ Importer/ }).click();
  await page.getByLabel("Organization Name").fill("Synthetic Mobile Buyer");
  await page.getByLabel("Country (ISO-2)").selectOption("AE");
  await page.getByLabel("Your Full Name").fill("Synthetic Buyer");
  await page.getByLabel("Work Email").fill(uniqueEmail("launch-mobile"));
  await page.getByLabel(/Password \(minimum/).fill("StrongAgriPass!2026");
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(page.getByLabel(/Password \(minimum/)).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: /Create Account & Continue/ }).click();
  await expect(page.getByRole("heading", { name: "Set up your workspace" })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByLabel("Business legal name")).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel(/Rice \(Basmati/).check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Complete setup" }).click();
  await expect(page.getByRole("heading", { name: "Setup complete" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(2);
});
