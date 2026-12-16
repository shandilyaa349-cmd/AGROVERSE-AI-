import { test, expect } from '@playwright/test';
import { DEMO_PASSWORD, FRONTEND_URL, loginUser } from '../helpers/api';

test('synthetic administrator can inspect operations and audit sections', async ({ request, page }) => {
  const admin = await loginUser(request, 'admin.demo@agroverse.example', DEMO_PASSWORD);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: admin.access_token, refresh: admin.refresh_token });
  await page.goto(`${FRONTEND_URL}/admin`);
  await expect(page.getByRole('heading', { name: 'Admin overview' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Platform health' })).toBeVisible();
  await page.getByLabel('From (UTC)').fill('2026-12-01');
  await page.getByLabel('Through (UTC)').fill('2026-12-15');
  const range = page.waitForResponse(r => r.url().includes('/admin/operations/overview?') && r.status() === 200);
  await page.getByRole('button', { name: 'Apply range' }).click();
  await range;
  const nav = page.getByRole('navigation', { name: 'Admin operations sections' });
  for (const [label, endpoint] of [['Users', 'users'], ['Companies', 'companies'], ['Research jobs', 'jobs'],
    ['Alerts', 'alerts'], ['Audit history', 'audit']] as const) {
    const resource = endpoint === 'alerts' ? 'overview' : endpoint;
    const response = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/admin/operations/' + resource) && r.status() === 200);
    await nav.getByRole('button', { name: label, exact: true }).click();
    await response;
    await expect(nav.getByRole('button', { name: label, exact: true })).toHaveAttribute('aria-current', 'page');
  }
});
