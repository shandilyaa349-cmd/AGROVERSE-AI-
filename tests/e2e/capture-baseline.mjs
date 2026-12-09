import { chromium } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_URL = process.env.E2E_FRONTEND_URL || 'http://127.0.0.1:3001';
const OUT_DIR = path.resolve(__dirname, 'screenshots', 'baseline-freeze');

const VIEWPORTS = [
  { name: '1440x900', width: 1440, height: 900 },
  { name: '768x1024', width: 768, height: 1024 },
  { name: '375x812', width: 375, height: 812 },
];

const ROUTES = [
  '/',
  '/categories',
  '/products',
  '/suppliers',
  '/buyers',
  '/rfqs',
  '/trade-intelligence',
  '/auth/login',
  '/dashboard',
  '/admin',
];

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const browser = await chromium.launch();
  try {
    let count = 0;
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await context.newPage();
      for (const route of ROUTES) {
        const safe = route === '/' ? 'home' : route.replace(/^\//, '').replace(/\//g, '_');
        await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'networkidle', timeout: 30_000 });
        await page.waitForTimeout(300);
        const dest = path.join(OUT_DIR, `${safe}-${vp.name}.png`);
        await page.screenshot({ path: dest, fullPage: true });
        count += 1;
      }
      await context.close();
    }
    console.log(`CAPTURED_SCREENSHOTS=${count} OUT_DIR=${OUT_DIR}`);
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
