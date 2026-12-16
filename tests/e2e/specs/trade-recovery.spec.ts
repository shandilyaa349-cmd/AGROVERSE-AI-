import { test, expect } from '@playwright/test';

test('trade data failure is retryable and distinct from an empty result', async ({ page }) => {
  let available = false;
  await page.route('**/trade-ai/observations*', route => available
    ? route.fulfill({ json: [] })
    : route.fulfill({ status: 503, json: { detail: 'Test data temporarily unavailable' } }));
  await page.goto('/trade-intelligence');
  const panel = page.locator('section').filter({ hasText: 'Trade flow observations' });
  const retry = panel.getByRole('button', { name: 'Retry' });
  await expect(retry).toBeVisible();
  await expect(panel.getByText('No trade data available yet')).toHaveCount(0);
  available = true;
  await retry.click();
  await expect(panel.getByText('No trade data available yet')).toBeVisible();
});

test('basmati guidance follows the selected trade lane on mobile', async ({ page }, testInfo) => {
  const touch = testInfo.project.use.hasTouch === true;
  if (!touch) await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => localStorage.setItem('agroverse_access_token', 'synthetic-test'));
  await page.route('**/api/v1/**', route => route.fulfill({
    json: route.request().url().endsWith('/auth/me')
      ? { user: { full_name: 'QA Test', email: 'qa@example.invalid' }, org: { name: 'QA' }, membership: { role: 'member' } }
      : []
  }));
  await page.goto('/trade-intelligence');
  const guide = page.getByText('India to UAE', { exact: false }).first();
  if (touch) await guide.tap();
  else await guide.click();
  await expect(page.getByRole('link', { name: 'APEDA contract registration' })).toHaveAttribute('href', 'https://apeda.gov.in/FAQs_Related_RCAC');
  await page.getByPlaceholder('Dest (AE)').first().fill('GB');
  await expect(guide).toHaveCount(0);
});
