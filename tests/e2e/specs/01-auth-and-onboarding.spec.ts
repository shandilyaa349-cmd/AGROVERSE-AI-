import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser, registerUser, uniqueEmail } from '../helpers/api';

test.describe('Authentication, Onboarding & Session Lifecycle', () => {
  test('register buyer, login, refresh token rotation, logout revocation & /auth/me', async ({ request, page }) => {
    const email = uniqueEmail('buyer-auth');
    const password = 'StrongAgriPass!2026';

    const reg = await registerUser(request, {
      email,
      password,
      fullName: 'Aarav Mehta',
      orgName: `Mehta Grain Imports ${Date.now()}`,
      orgType: 'buyer',
      countryCode: 'AE',
    });

    expect(reg.access_token).toBeTruthy();
    expect(reg.refresh_token).toBeTruthy();

    // /auth/me succeeds with Bearer token
    const meRes = await request.get(`${API_BASE}/auth/me`, {
      headers: authHeaders(reg.access_token),
    });
    expect(meRes.status()).toBe(200);
    const me = await meRes.json();
    expect(me.user.email).toBe(email);

    // Refresh rotates token and rejects reuse of old refresh token
    const refreshRes = await request.post(`${API_BASE}/auth/refresh`, {
      data: { refresh_token: reg.refresh_token },
    });
    expect(refreshRes.status()).toBe(200);
    const refreshed = await refreshRes.json();
    expect(refreshed.access_token).toBeTruthy();
    expect(refreshed.refresh_token).not.toBe(reg.refresh_token);

    const replayRes = await request.post(`${API_BASE}/auth/refresh`, {
      data: { refresh_token: reg.refresh_token },
    });
    expect(replayRes.status()).toBe(401);

    // Re-login after token family invalidation
    const login = await loginUser(request, email, password, { skipCache: true });
    expect(login.access_token).toBeTruthy();

    // Logout revokes session
    const logoutRes = await request.post(`${API_BASE}/auth/logout`, {
      headers: authHeaders(login.access_token),
      data: { refresh_token: login.refresh_token },
    });
    expect(logoutRes.status()).toBe(200);

    const postLogoutRefresh = await request.post(`${API_BASE}/auth/refresh`, {
      data: { refresh_token: login.refresh_token },
    });
    expect(postLogoutRefresh.status()).toBe(401);

    // Browser UI login flow with demo buyer -> redirects to /dashboard
    await page.goto(`${FRONTEND_URL}/auth/login`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).not.toContainText(/Bot protection is not configured|Local Dev Mode — no challenge required/i);
    await expect(page.locator('input[type="email"]')).toBeVisible();
    await page.fill('input[type="email"]', 'buyer.demo@agroverse.example');
    await page.fill('input[type="password"]', DEMO_PASSWORD);
    await page.getByRole('main').getByRole('button', { name: 'Sign In', exact: true }).click();
    await page.waitForURL(/\/dashboard/, { timeout: 15_000 });
    await expect(page.locator('body')).toContainText(/Dashboard|Al-Noor|Tariq/i);
  });

  test('account recovery request returns generic 202 without enumerating emails', async ({ request, page }) => {
    const res = await request.post(`${API_BASE}/auth/recovery/request`, {
      data: { email: 'nonexistent-user@agroverse-e2e.org' },
    });
    expect(res.status()).toBe(202);

    await page.goto(`${FRONTEND_URL}/auth/register`);
    await expect(page.locator('body')).toContainText(/Register|Create|Organization/i);
    await expect(page.locator('body')).not.toContainText(/Bot protection is not configured|Local Dev Mode — no challenge required/i);
  });
});
