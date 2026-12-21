import { expect, test } from "@playwright/test";

test.use({ serviceWorkers: "block" });

test("provider settings save and test without returning a key", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("agroverse_access_token", "synthetic-token"));
  await page.route("**/api/ask/conversations*", route => route.fulfill({ json: [] }));
  const provider = { id: "groq", name: "Groq", local: false, enabled: false, model: "", base_url: "",
    daily_limit: 20, status: "not_tested", configured: false, credential_source: "none", last_checked_at: null,
    reviewed_vision: false, models: [] };
  let saved = false;
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path === "/auth/me") return route.fulfill({ json: { user: { id: "user", full_name: "Synthetic" },
      org: { id: "org", name: "Synthetic", org_type: "buyer" }, membership: { role: "owner" } } });
    if (path === "/ai-providers") return route.fulfill({ json: { can_manage: true, cloud_inference_enabled: false,
      providers: [provider] } });
    if (path === "/ai-providers/groq" && route.request().method() === "PUT") {
      const body = route.request().postDataJSON();
      expect(body.api_key).toBe("synthetic-test-key");
      saved = true;
      return route.fulfill({ json: { ...provider, enabled: true, configured: true, credential_source: "vault" } });
    }
    if (path === "/ai-providers/groq/test") return route.fulfill({ json: { ...provider, enabled: true,
      configured: true, credential_source: "vault", status: "connected", models: [{ id: "synthetic/model" }] } });
    return route.fulfill({ json: {} });
  });
  await page.goto("/settings/ai-providers");
  await page.getByLabel("Enable for workspace").check();
  await page.getByLabel("New API key").fill("synthetic-test-key");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved. Test the connection to refresh models.")).toBeVisible();
  expect(saved).toBe(true);
  await expect(page.getByLabel("New API key")).toHaveValue("");
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText("Connection result · connected")).toBeVisible();
});
