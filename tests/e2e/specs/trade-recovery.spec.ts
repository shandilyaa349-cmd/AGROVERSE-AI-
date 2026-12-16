import { test, expect } from '@playwright/test';
import { DEMO_PASSWORD, loginUser } from '../helpers/api';

test('trade data failure is retryable and distinct from an empty result', async ({ page, request }) => {
  const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD!);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: buyer.access_token, refresh: buyer.refresh_token });
  let available = false;
  await page.route('**/trade-ai/observations*', route => route.fulfill({
    status: available ? 200 : 503, json: available ? [] : { detail: 'Test data temporarily unavailable' },
    headers: { 'access-control-allow-origin': '*' },
  }));
  await page.goto('/trade-intelligence');
  await page.getByText('Existing trade tools and matching').click();
  const panel = page.locator('section').filter({ hasText: 'Trade flow observations' });
  const retry = panel.getByRole('button', { name: 'Retry' });
  await expect(retry).toBeVisible();
  await expect(panel.getByText('No trade data available yet')).toHaveCount(0);
  available = true;
  await retry.click();
  await expect(panel.getByText('No trade data available yet')).toBeVisible();
});

test('basmati guidance follows the selected trade lane on mobile', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD!);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: buyer.access_token, refresh: buyer.refresh_token });
  await page.goto('/trade-intelligence');
  await expect(page.getByText('Basmati contract registration')).toBeVisible();
  await expect(page.getByText('Food import law')).toBeVisible();
  await page.getByLabel('Destination country').selectOption('GB');
  await page.getByRole('button', { name: 'Apply filters' }).click();
  await expect(page.getByText('Food import law')).toHaveCount(0);
});
