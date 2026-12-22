// Real browser checks against phase4-run.py's disposable services only.
const { chromium } = require('@playwright/test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function main() {
  const web = process.env.PHASE4_WEB, api = process.env.PHASE4_API;
  assert(web && api && process.env.PHASE4_PASSWORD, 'Use phase4-run.py');
  for (const origin of [web, api]) assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  const browser = await chromium.launch({ executablePath: process.env.PHASE4_BROWSER ||
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true });
  const results = [];
  let activePage;
  const authEvents = [];
  let failNextSessionCheck = false;
  async function check(name, fn) {
    try { await fn(); results.push({ name, result: 'pass' }); }
    catch (e) {
      const headings = activePage ? await activePage.getByRole('heading').allTextContents().catch(() => []) : [];
      const pathname = activePage ? new URL(activePage.url()).pathname : '';
      const stored = activePage ? await activePage.evaluate(() => Boolean(localStorage.getItem('agroverse_access_token'))).catch(() => null) : null;
      results.push({ name, result: 'fail', pathname, headings: headings.slice(0, 5), stored, authEvents: authEvents.slice(-15),
        error: String(e.message).replace(/Bearer\s+\S+/g, '[redacted]').slice(0, 700) });
    }
    fs.writeFileSync(process.env.PHASE4_RESULT_PATH || path.join(__dirname, 'phase4-browser-results.json'), JSON.stringify(results, null, 2) + '\n');
    console.log(`${results.at(-1).result.toUpperCase()} ${name}`);
  }
  try {
    for (const viewport of [{ width: 1440, height: 900 }, { width: 375, height: 812 }]) {
      const context = await browser.newContext({ viewport, acceptDownloads: true, serviceWorkers: 'block' });
      await context.route('**/*', async route => {
        const u = new URL(route.request().url());
        // The verified build uses a relative /api URL. Route it to the
        // disposable backend, without contacting any existing local service.
        if ((u.origin === web && u.pathname.startsWith('/api/')) || u.origin === 'http://127.0.0.1:8001') {
          try {
            if (failNextSessionCheck && u.pathname === '/api/v1/auth/me') {
              failNextSessionCheck = false;
              return await route.fulfill({ status: 429, json: { code: 'rate_limit_exceeded' } });
            }
            const response = await route.fetch({ url: api + u.pathname + u.search, maxRedirects: 0 });
            if (/\/auth\/(me|refresh|login|logout)$/.test(u.pathname)) {
              authEvents.push({ path: u.pathname, status: response.status() });
            }
            return await route.fulfill({ response });
          } catch {
            // Navigation or context shutdown can cancel in-flight requests.
            return await route.abort().catch(() => {});
          }
        }
        return [web, api].includes(u.origin) ? route.continue() : route.abort();
      });
      const page = await context.newPage();
      activePage = page;
      page.setDefaultTimeout(20000);
      const prefix = `${viewport.width}px`;
      await check(`${prefix} login and protected return`, async () => {
        await page.goto(`${web}/auth/login?next=%2Fask`, { waitUntil: 'domcontentloaded', timeout: 120000 });
        await page.getByLabel('Work Email').fill('phase4-buyer@example.com');
        await page.getByLabel('Password', { exact: true }).fill('incorrect-synthetic-password');
        await page.getByRole('button', { name: 'Sign In', exact: true }).click();
        await page.getByRole('alert').first().waitFor();
        await page.getByLabel('Password', { exact: true }).fill(process.env.PHASE4_PASSWORD);
        await page.getByRole('button', { name: 'Sign In', exact: true }).click();
        await page.waitForURL('**/ask', { timeout: 30000, waitUntil: 'domcontentloaded' });
        await page.getByRole('textbox', { name: 'Research question' }).waitFor({ timeout: 120000 });
      });
      await check(`${prefix} ASK calculation and persistence`, async () => {
        await page.goto(`${web}/ask`, { waitUntil: 'domcontentloaded', timeout: 120000 });
        const input = page.getByRole('textbox', { name: 'Research question' });
        await input.fill('We have 30 tonnes of rice and sold 20 tonnes. How many tonnes remain?');
        const submitted = page.waitForResponse(r => r.url().includes('/messages') && r.request().method() === 'POST', { timeout: 60000 });
        await input.press('Enter');
        const response = await submitted;
        assert.equal(response.status(), 201);
        await page.waitForURL('**/*conv=*', { timeout: 60000 });
        await page.getByText(/Research · (Completed|Partial)/i).first().waitFor({ timeout: 120000 });
        await page.reload({ waitUntil: 'domcontentloaded', timeout: 120000 });
        await page.getByText(/30 tonnes of rice and sold 20 tonnes/i).filter({ visible: true }).first().waitFor({ timeout: 60000 });
      });
      await check(`${prefix} ASK upload validation`, async () => {
        await page.goto(`${web}/ask`, { waitUntil: 'domcontentloaded', timeout: 120000 });
        const file = page.locator('input[type=file]').first();
        await file.setInputFiles({ name: 'invalid.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('test') });
        await page.getByRole('alert').filter({ hasText: 'Choose a supported document or image' }).waitFor();
        const upload = page.waitForResponse(r => r.url().includes('/api/ask/documents') && r.request().method() === 'POST', { timeout: 60000 });
        await file.setInputFiles({ name: 'synthetic-rice.txt', mimeType: 'text/plain', buffer: Buffer.from('Synthetic rice shipment: 30 tonnes.') });
        assert((await upload).ok(), 'ASK upload failed');
      });
      await check(`${prefix} temporary session failure recovery`, async () => {
        await page.goto(web + '/ask', { waitUntil: 'domcontentloaded' });
        await page.getByRole('heading', { name: 'ASK AI', exact: true }).waitFor();
        failNextSessionCheck = true;
        await page.reload({ waitUntil: 'domcontentloaded' });
        const retry = page.getByRole('button', { name: 'Retry session verification' });
        await retry.waitFor();
        await retry.click();
        await page.getByRole('heading', { name: 'ASK AI', exact: true }).waitFor();
        await retry.waitFor({ state: 'hidden' });
      });
      await check(`${prefix} research report create, edit and export`, async () => {
        await page.goto(`${web}/research-reports`, { waitUntil: 'domcontentloaded', timeout: 120000 });
        await page.getByRole('button', { name: 'New report' }).click({ timeout: 120000 });
        const dialog = page.getByRole('dialog');
        await dialog.getByLabel('Report title').fill(`Synthetic rice report ${viewport.width}`);
        await dialog.getByRole('textbox', { name: 'Commodity', exact: true }).fill('Rice');
        await dialog.getByRole('textbox', { name: 'Country', exact: true }).fill('India');
        await dialog.getByRole('button', { name: 'Create draft' }).click();
        await page.waitForURL('**/research-reports/*', { timeout: 60000 });
        await page.getByLabel('Report title').fill(`Synthetic edited report ${viewport.width}`);
        const saved = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().includes('/research-reports/'), { timeout: 60000 });
        assert((await saved).ok(), 'Report save failed');
        const download = page.waitForEvent('download', { timeout: 60000 });
        await page.getByRole('button', { name: 'Markdown' }).click();
        assert((await download).suggestedFilename().endsWith('.md'));
        await page.getByRole('button', { name: 'history', exact: true }).click();
        await page.getByText(/Version history/).waitFor();
      });
      await check(`${prefix} document upload`, async () => {
        await page.goto(`${web}/document-intelligence`, { waitUntil: 'domcontentloaded', timeout: 120000 });
        await page.getByLabel('File', { exact: true }).setInputFiles({ name: 'synthetic-invoice.txt', mimeType: 'text/plain',
          buffer: Buffer.from('Invoice Number: SYN-001\nCommodity: Rice\nQuantity: 30 tonnes\nTotal: 3000 USD') });
        const uploaded = page.waitForResponse(r => r.request().method() === 'POST' && /\/document-intelligence$/.test(r.url()), { timeout: 60000 });
        await page.getByRole('button', { name: 'Upload and queue' }).click();
        assert((await uploaded).ok(), 'Document upload failed');
        await page.waitForURL('**/document-intelligence/*', { timeout: 60000 });
      });
      await check(`${prefix} responsive layouts`, async () => {
        for (const [url, heading] of [['/ask', /ASK/], ['/research-reports', 'Research Reports'],
          ['/document-intelligence', 'Document Intelligence']]) {
          await page.goto(web + url, { waitUntil: 'domcontentloaded', timeout: 120000 });
          await page.getByRole('heading', { name: heading }).first().waitFor({ timeout: 30000 });
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
          assert(overflow <= 2, `${url} horizontal overflow ${overflow}px`);
        }
      });
      await check(`${prefix} workspace navigation and local model controls`, async () => {
        for (const [url, heading] of [['/dashboard', 'Organization dashboard'],
          ['/settings/ai-providers', 'AI providers'], ['/buyers', 'Buyer Finder'],
          ['/suppliers', 'Supplier Finder'], ['/trade-intelligence', 'Agricultural market research'],
          ['/verification', 'Compliance & Verification'], ['/orders', 'Agreed orders'],
          ['/notifications', 'In-App Notifications']]) {
          const response = await page.goto(web + url, { waitUntil: 'domcontentloaded' });
          assert(response && response.ok(), `${url} returned an error`);
          await page.getByRole('heading', { name: heading, exact: true }).first().waitFor();
        }
        await page.goto(web + '/ask', { waitUntil: 'domcontentloaded' });
        await page.locator('details.ask-model-panel > summary').click();
        const model = page.getByLabel('AI model', { exact: true });
        await model.selectOption('profile:local_only');
        assert.equal(await model.inputValue(), 'profile:local_only');
        await page.getByRole('link', { name: 'Manage providers' }).waitFor();
      });
      await check(`${prefix} registration form`, async () => {
        // Reuse the context's restricted network routing with a fresh session.
        await context.clearCookies();
        await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
        await page.goto(web + '/auth/register', { waitUntil: 'domcontentloaded' });
        await page.getByRole('button', { name: /Buyer \/ Importer/ }).click();
        await page.getByLabel('Organization Name').fill(`Synthetic UI ${viewport.width}`);
        await page.getByLabel('Country (ISO-2)').selectOption('IN');
        await page.getByLabel('Your Full Name').fill('Synthetic User');
        await page.getByLabel('Work Email').fill(`phase4-ui-${viewport.width}@example.com`);
        await page.getByLabel(/Password \(minimum/).fill(process.env.PHASE4_PASSWORD);
        await page.getByRole('button', { name: 'Create Account & Continue' }).click();
        await page.waitForURL('**/onboarding', { waitUntil: 'domcontentloaded', timeout: 30000 });
      });
      await context.close();
    }
  } finally {
    await browser.close();
    fs.writeFileSync(process.env.PHASE4_RESULT_PATH || path.join(__dirname, 'phase4-browser-results.json'), JSON.stringify(results, null, 2) + '\n');
  }
  if (results.some(r => r.result === 'fail')) process.exitCode = 1;
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
