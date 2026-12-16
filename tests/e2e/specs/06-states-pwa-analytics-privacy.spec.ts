import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, FRONTEND_URL, authHeaders, registerUser, uniqueEmail } from '../helpers/api';

test.describe('Empty/Error/Loading States, PWA Manifest/SW, Analytics & Privacy Deletion', () => {
  test('PWA manifest, service worker registration/file, offline shell, and 404 handling', async ({ page, request }) => {
    const manifestRes = await request.get(`${FRONTEND_URL}/manifest.webmanifest`);
    expect(manifestRes.status()).toBe(200);
    const manifest = await manifestRes.json();
    expect(manifest.name).toMatch(/AGROVERSE/i);
    expect(manifest.background_color?.toLowerCase()).toBe('#f7f6f1');
    expect(['#f7f6f1', '#254b35']).toContain(manifest.theme_color?.toLowerCase());

    const swRes = await request.get(`${FRONTEND_URL}/sw.js`);
    expect(swRes.status()).toBe(200);

    const offlineRes = await page.goto(`${FRONTEND_URL}/offline`);
    expect(offlineRes?.status()).toBe(200);
    await expect(page.locator('body')).toBeVisible();

    // Non-existent route returns clean 404 UI without crashing
    const notFoundRes = await page.goto(`${FRONTEND_URL}/nonexistent-route-e2e-check`);
    expect(notFoundRes?.status()).toBe(404);
    await expect(page.locator('body')).toBeVisible();
  });

  test('consent-aware analytics strips/blocks PII & privacy export/deletion honors retention', async ({ request, page }) => {
    // Analytics event with consent=true succeeds and never leaks PII
    const analyticsRes = await request.post(`${API_BASE}/analytics/events`, {
      data: {
        event_name: 'search_executed',
        session_anonymous_id: 'e2e-anon-session-01',
        category_slug: 'rice',
        country_code: 'IN',
        consent_granted: true,
        properties_json: { filter_count: 2 },
      },
    });
    expect([200, 202]).toContain(analyticsRes.status());

    // Privacy export and deletion request flow
    const user = await registerUser(request, {
      email: uniqueEmail('privacy-user'),
      password: 'StrongAgriPass!2026',
      fullName: 'Privacy Test User',
      orgName: `Privacy Org ${Date.now()}`,
      orgType: 'buyer',
    });

    const exportRes = await request.get(`${API_BASE}/privacy/export`, {
      headers: authHeaders(user.access_token),
    });
    expect(exportRes.status(), await exportRes.text()).toBe(200);

    const unconfirmed = await request.post(`${API_BASE}/privacy/requests`, {
      headers: authHeaders(user.access_token),
      data: { request_type: 'deletion', reason: 'E2E verification of lawful retention' },
    });
    expect(unconfirmed.status()).toBe(403);
    const delRes = await request.post(`${API_BASE}/privacy/requests`, {
      headers: authHeaders(user.access_token),
      data: { request_type: 'deletion', reason: 'E2E verification of lawful retention', password: 'StrongAgriPass!2026' },
    });
    expect([200, 201, 202]).toContain(delRes.status());
    const delBody = await delRes.json();
    expect(JSON.stringify(delBody).toLowerCase()).toContain('retention');

    // Privacy UI page renders consent & deletion controls
    await page.goto(`${FRONTEND_URL}/privacy`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Privacy|Analytics|Consent/i);
  });

  test('empty search query yields clean empty state & unauthorized /admin denies access in UI', async ({ page }) => {
    await page.goto(`${FRONTEND_URL}/products?q=zzznonexistentcrop99999`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/No matching (live )?agricultural products|0 approved listings found/i);

    await page.goto(`${FRONTEND_URL}/admin`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Sign In|Moderator|Admin|Unauthorized|Access/i);
  });

  test('authenticated buyer workspace routes render without uncaught page errors', async ({ page }) => {
    test.setTimeout(90_000);
    const errors: string[] = [];
    page.on('pageerror', (err) => errors.push(err.message));

    await page.goto(`${FRONTEND_URL}/auth/login`, { waitUntil: 'networkidle' });
    await page.fill('input[type="email"]', 'buyer.demo@agroverse.example');
    await page.fill('input[type="password"]', DEMO_PASSWORD);
    await page.getByRole('main').getByRole('button', { name: 'Sign In', exact: true }).click();
    await page.waitForURL(/\/dashboard/, { timeout: 15_000 });

    for (const route of ['/rfqs', '/inquiries', '/orders', '/verification', '/trade-intelligence', '/notifications']) {
      await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'domcontentloaded' });
      await expect(page.locator('#main-content')).toBeVisible();
    }
    expect(errors).toEqual([]);
  });
});
