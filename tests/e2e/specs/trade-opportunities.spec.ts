import { expect, test } from "@playwright/test";

test.use({ serviceWorkers: "block" });

const source = { id: "synthetic", reporter: "AE", partner: "WLD", flow: "import", year: 2024,
  value_usd: 200, quantity: 10, unit: "kg", source: "Synthetic fixture", source_id: "fixture",
  source_url: "https://example.org/trade", dataset_id: "fixture", retrieved_at: "2025-01-01T00:00:00Z",
  hs_version: "H6", is_demo: true, is_estimate: false };

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("agroverse_access_token", "synthetic-token"));
  await page.route("**/api/ask/conversations*", route => route.fulfill({ json: [] }));
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path === "/auth/me") return route.fulfill({ json: { user: { id: "user", full_name: "Synthetic Buyer" },
      org: { id: "org", name: "Synthetic", org_type: "buyer" }, membership: { role: "owner" } } });
    if (path === "/trade-opportunities/countries") return route.fulfill({ json: [
      { code: "IN", name: "India" }, { code: "AE", name: "United Arab Emirates" }, { code: "GB", name: "United Kingdom" }] });
    if (path === "/trade-opportunities/compare") {
      const body = route.request().postDataJSON();
      return route.fulfill({ json: { year: 2024, cohort: { hs_version: "H6", is_demo: true },
        limitations: ["Synthetic data; historical imports are not orders."],
        markets: (body.markets.length ? body.markets : ["AE", "GB"]).map((country: string) => ({
          country, score: 75, factors: { demand: 100, growth: 50, access: null }, missing: ["access"],
          observation: { ...source, reporter: country }, previous: { ...source, value_usd: 100 },
          reasons: ["Synthetic comparison"], guidance: [] })) } });
    }
    if (path === "/trade-opportunities/observations") return route.fulfill({ json: [source] });
    if (path === "/trade-opportunities/access") return route.fulfill({ json: { can_manage: true, assessments: {} } });
    if (path === "/trade-opportunities/monitors" && route.request().method() === "POST")
      return route.fulfill({ status: 201, json: { id: "monitor" } });
    if (path === "/ai-providers") return route.fulfill({ json: { can_manage: true, providers: [] } });
    if (path === "/ai-routing/policy") return route.fulfill({ json: { config: { allowed_providers: [], fallbacks: [], custom_order: [] } } });
    if (path === "/ai-routing/preview") return route.fulfill({ json: { reason: "Synthetic local routing" } });
    return route.fulfill({ json: [] });
  });
});

test("comparison and source controls work on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/trade-intelligence/opportunities");
  await expect(page.getByRole("heading", { name: "Global trade opportunities" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Synthetic fixture" }).first()).toHaveAttribute("href", "https://example.org/trade");
  await page.getByRole("button", { name: "Compare markets" }).click();
  await expect(page.getByRole("heading", { name: "Market comparison" })).toBeVisible();
  await page.getByText("Record a reviewed access assessment").click();
  await expect(page.getByRole("button", { name: "Save assessment" })).toBeDisabled();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

