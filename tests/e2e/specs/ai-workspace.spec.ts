import { test, expect } from '@playwright/test';

test.use({ serviceWorkers: 'block' });

const definition = {
  ref: 'builtin:trade_intelligence', kind: 'agent', name: 'Trade Intelligence',
  status: 'saved', visibility: 'organization', version: 1, builtin: true, favorite: false,
  config: {
    description: 'Review sourced trade evidence.', instructions: '',
    inputs: ['commodity', 'origin', 'destination'], steps: ['trade', 'report'],
    allowed_tools: ['research', 'report'], max_seconds: 60, profile: 'local_only', model: '',
    defaults: { commodity: 'Basmati rice', origin: 'IN', destination: 'AE' },
  },
};
const policy = { allowed_providers: ['ollama'], default_model: 'ollama|local', fallbacks: [],
  custom_order: [], local_only: true, allow_private_cloud: false, comparison_enabled: false };

test.beforeEach(async ({ page }) => {
  let run: Record<string, unknown> | undefined;
  await page.addInitScript(() => localStorage.setItem('agroverse_access_token', 'synthetic-token'));
  await page.route('**/api/ask/conversations*', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '');
    if (path === '/auth/me') return route.fulfill({ json: {
      user: { id: 'user', full_name: 'Synthetic Buyer', email: 'buyer@example.invalid' },
      org: { id: 'org', name: 'Synthetic workspace', org_type: 'buyer' }, membership: { role: 'owner' },
    } });
    if (path === '/ai-workspace/runs' && route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      expect(body.inputs).toEqual(definition.config.defaults);
      run = { id: 'run-1', name: definition.name, status: 'queued', ref: definition.ref,
        inputs: body.inputs, saved: false, is_owner: true, visibility: 'private',
        created_at: '2026-12-18T00:00:00Z', updated_at: '2026-12-18T00:00:00Z',
        steps: [{ kind: 'trade', status: 'queued' }] };
      return route.fulfill({ status: 201, json: run });
    }
    if (path === '/ai-workspace/overview') {
      if (run) run = { ...run, status: 'completed', steps: [{ kind: 'trade', status: 'completed',
        output: { answer: 'Synthetic evidence summary.', provider: 'ollama:local',
          sources: [{ title: 'Synthetic source', url: 'https://example.invalid/trade', retrieved_at: '2026-12-18T00:00:00Z' }] } }] };
      return route.fulfill({ json: { conversations: [], runs: run ? [run] : [], shared_reports: [], recent_jobs: [] } });
    }
    if (path === '/ai-workspace/runs/run-1/save-report') {
      run = { ...run, saved: true };
      return route.fulfill({ json: run });
    }
    const data = path === '/ai-workspace/definitions' ? [definition]
      : path === '/ai-workspace/schedules' ? []
      : path === '/ai-providers' ? { can_manage: true, providers: [{ id: 'ollama', name: 'Ollama',
        local: true, enabled: true, status: 'connected', model: 'local', models: [{ id: 'local' }] }] }
      : path === '/ai-routing/policy' ? { config: policy }
      : path === '/ai-routing/preview' ? { reason: 'Local-only synthetic routing.' } : {};
    return route.fulfill({ json: data });
  });
});

test('runs a synthetic trade workflow and saves its sourced report', async ({ page }) => {
  await page.goto('/ai-workspace');
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  await page.getByRole('article').filter({ hasText: 'Trade Intelligence' }).getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.getByRole('textbox', { name: 'Commodity *' })).toHaveValue('Basmati rice');
  await page.getByRole('button', { name: 'Start workflow' }).click();
  await expect(page.getByText('Synthetic evidence summary.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Synthetic source' })).toHaveAttribute('href', 'https://example.invalid/trade');
  await page.getByRole('button', { name: 'Save report' }).click();
  await expect(page.getByRole('button', { name: 'Report saved' })).toBeVisible();
});

test('mobile workspace navigation and template search', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/ai-workspace');
  await page.getByRole('button', { name: 'Workspace navigation' }).click();
  await page.getByRole('button', { name: 'Templates', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Templates' })).toBeVisible();
  await page.getByPlaceholder('Search name or description').fill('rice');
  await expect(page.getByText('No matching definitions.')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
