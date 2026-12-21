import { test, expect } from '@playwright/test';

test.use({ serviceWorkers: 'block' });

const policy = {
  allowed_providers: ['ollama', 'groq'], default_model: 'ollama|local', fallbacks: [], custom_order: [],
  local_only: false, allow_private_cloud: false, comparison_enabled: true, timeout_seconds: 20,
  retry_limit: 0, daily_budget_usd: 0, monthly_budget_usd: 0, per_request_usd: 0.5,
  daily_requests: 100, daily_research_requests: 30,
};

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('agroverse_access_token', 'synthetic-token'));
  await page.route('**/api/ask/conversations*', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '');
    const data = path === '/auth/me' ? {
      user: { id: 'user', full_name: 'Synthetic Admin', email: 'admin@example.invalid' },
      org: { id: 'org', name: 'Synthetic workspace', org_type: 'buyer' },
      membership: { role: 'owner' },
    } : path === '/ai-routing/policy' ? { config: policy, models: ['ollama|local', 'groq|cloud'] }
      : path === '/ai-providers' ? { can_manage: true, providers: [
        { id: 'ollama', name: 'Ollama', local: true, enabled: true, model: 'local', status: 'connected', models: [{ id: 'local' }] },
        { id: 'groq', name: 'Groq', local: false, enabled: true, model: 'cloud', status: 'connected', models: [{ id: 'cloud' }] },
      ] } : path === '/ai-routing/usage' ? { rows: [], budget_usage: { daily_usd: 0, monthly_usd: 0 } }
      : path === '/ai-routing/health' ? { providers: [] }
      : path === '/ai-routing/comparisons/preview' ? { models: [
        { model: 'ollama|local', local: true, estimated_max_usd: null },
        { model: 'groq|cloud', local: false, estimated_max_usd: 0.01 },
      ] } : path === '/ai-routing/comparisons' ? {
        id: 'comparison', question: 'Synthetic rice', status: 'completed', preferred: null, saved: false,
        results: ['ollama|local', 'groq|cloud'].map(model => ({ model, status: 'completed', latency_ms: 20, answer: 'Synthetic answer' })),
      } : {};
    await route.fulfill({ json: data });
  });
});

test('routing and budget settings render on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/settings/ai-routing');
  await expect(page.getByRole('heading', { name: 'Routing policy' })).toBeVisible();
  await page.getByLabel('Enforce local only').check();
  await page.getByRole('button', { name: 'Save routing policy' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Workspace policy saved' })).toBeVisible();
  await page.getByRole('link', { name: 'Cost controls' }).click();
  await expect(page.getByText('No recorded usage in this period.')).toBeVisible();
});

test('arena requires approval before running a comparison', async ({ page }) => {
  await page.goto('/model-arena');
  await page.getByLabel('ollama|local').check();
  await page.getByLabel('groq|cloud').check();
  await page.getByLabel('Authorize maximum USD for groq|cloud').fill('0.02');
  await page.getByRole('button', { name: 'Review estimate' }).click();
  const run = page.getByRole('button', { name: 'Run comparison' });
  await expect(run).toBeDisabled();
  await page.getByLabel('Approve sending this question').check();
  await run.click();
  await expect(page.getByText('Synthetic answer')).toHaveCount(2);
});
