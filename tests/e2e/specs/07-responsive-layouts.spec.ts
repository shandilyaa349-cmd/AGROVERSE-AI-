import { test, expect } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { FRONTEND_URL } from '../helpers/api';

const VIEWPORTS = [
  { name: 'mobile-375', width: 375, height: 812 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'desktop-1440', width: 1440, height: 900 },
];

const ROUTES = ['/', '/products', '/suppliers', '/rfqs', '/auth/login'];

test.describe('Responsive Layout Checks (375px, 768px, 1440px)', () => {
  const screenshotDir = process.env.E2E_ARTIFACT_DIR || path.resolve(__dirname, '..', 'screenshots');

  test.beforeAll(() => {
    fs.mkdirSync(screenshotDir, { recursive: true });
  });

  for (const vp of VIEWPORTS) {
    test(`no horizontal overflow and screenshot capture at ${vp.width}x${vp.height}`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      for (const route of ROUTES) {
        await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'networkidle' });
        await expect(page.locator('body')).toBeVisible();

        const overflow = await page.evaluate(() => {
          return document.documentElement.scrollWidth - document.documentElement.clientWidth;
        });
        expect(overflow, `Horizontal overflow on ${route} at ${vp.width}px`).toBeLessThanOrEqual(2);

        const safeName = route === '/' ? 'home' : route.replace(/^\//, '').replace(/\//g, '_');
        await page.screenshot({
          path: path.join(screenshotDir, `${safeName}-${vp.name}.png`),
          fullPage: true,
        });
      }
    });
  }
});
