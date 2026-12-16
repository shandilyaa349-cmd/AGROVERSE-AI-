import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser } from '../helpers/api';

test('local route, responsive, theme and timing audit', async ({ browser, request }) => {
  test.setTimeout(300_000);
  const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD);
  const admin = await loginUser(request, 'admin.demo@agroverse.example', DEMO_PASSWORD);
  const publicRoutes = ['/', '/about', '/faq', '/help', '/contact', '/privacy-policy', '/auth/login', '/auth/register', '/auth/recovery', '/categories', '/products', '/suppliers', '/buyers'];
  const workspaceRoutes = ['/dashboard', '/ask', '/rfqs', '/orders', '/shortlist', '/trade-intelligence', '/onboarding', '/settings', '/privacy', '/inquiries', '/notifications', '/verification', '/approvals', '/outreach'];
  const errors: string[] = [];
  const timings: Record<string, { domMs: number; lcpMs: number | null; cls: number }> = {};
  for (const width of [390, 1440]) {
    for (const [role, routes, session] of [
      ['public', publicRoutes, undefined], ['buyer', workspaceRoutes, buyer],
      ['admin', ['/admin', '/admin/support'], admin],
    ] as const) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: 'block' });
      await context.addInitScript(() => {
        const metrics = { lcp: null as number | null, cls: 0 };
        Object.assign(window, { __auditMetrics: metrics });
        if (PerformanceObserver.supportedEntryTypes.includes('largest-contentful-paint')) {
          new PerformanceObserver(list => { for (const entry of list.getEntries()) metrics.lcp = entry.startTime; })
            .observe({ type: 'largest-contentful-paint', buffered: true });
        }
        if (PerformanceObserver.supportedEntryTypes.includes('layout-shift')) {
          new PerformanceObserver(list => {
            for (const entry of list.getEntries()) {
              const shift = entry as PerformanceEntry & { hadRecentInput: boolean; value: number };
              if (!shift.hadRecentInput) metrics.cls += shift.value;
            }
          }).observe({ type: 'layout-shift', buffered: true });
        }
      });
      if (session) await context.addInitScript(({ access, refresh }) => {
        localStorage.setItem('agroverse_access_token', access);
        localStorage.setItem('agroverse_refresh_token', refresh);
      }, { access: session.access_token, refresh: session.refresh_token });
      await context.route('**/*', route => {
        const host = new URL(route.request().url()).hostname;
        return ['127.0.0.1', 'localhost'].includes(host) ? route.continue() : route.abort();
      });
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(`${role} ${page.url()}: ${error.message}`));
      for (const route of routes) {
        const response = await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'domcontentloaded' });
        expect(response?.status(), `${role} ${route}`).toBeLessThan(400);
        await expect(page.locator('#main-content')).toBeVisible();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow, `${role} ${route} at ${width}px`).toBeLessThanOrEqual(2);
        if (['/', '/products', '/ask', '/dashboard'].includes(route)) {
          await page.waitForTimeout(250);
          timings[`${role} ${route} ${width}`] = await page.evaluate(() => {
            const metrics = (window as Window & { __auditMetrics: { lcp: number | null; cls: number } }).__auditMetrics;
            const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
            return { domMs: Math.round(nav.domContentLoadedEventEnd), lcpMs: metrics.lcp === null ? null : Math.round(metrics.lcp), cls: +metrics.cls.toFixed(4) };
          });
        }
      }
      if (role === 'buyer') {
        await page.evaluate(() => localStorage.setItem('agroverse:theme', 'dark'));
        await page.reload({ waitUntil: 'domcontentloaded' });
        await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
        await page.keyboard.press('Tab');
        expect(await page.evaluate(() => document.activeElement?.tagName)).not.toBe('BODY');
      }
      await context.close();
    }
  }
  expect(errors).toEqual([]);
  const samples: number[] = [];
  for (let batch = 0; batch < 6; batch++) {
    await Promise.all(Array.from({ length: 4 }, async () => {
      const start = Date.now();
      const response = await request.get(`${API_BASE}/products?page=1&page_size=20`, { headers: authHeaders(buyer.access_token) });
      expect(response.status()).toBe(200);
      samples.push(Date.now() - start);
    }));
  }
  samples.sort((a, b) => a - b);
  console.log('LOCAL_TIMINGS', JSON.stringify({ navigationMs: timings, apiSamples: samples.length,
    apiP50Ms: samples[Math.ceil(samples.length * .5) - 1], apiP95Ms: samples[Math.ceil(samples.length * .95) - 1] }));
});
