import { test, expect, type Locator } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { BACKEND_URL, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser } from '../helpers/api';

const ASK_VIEWPORTS = [
  { name: 'mobile-375', width: 375, height: 812 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'desktop-1440', width: 1440, height: 900 },
];

test.describe('V2.5 ASK Workspace (/ask) & Local-First Execution', () => {
  test('renders ASK — by Aman Shandilya with zero TinyFish branding & supports responsive layouts', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (err) => errors.push(err.message));

    const screenshotDir = process.env.E2E_ARTIFACT_DIR || path.resolve(__dirname, '..', 'screenshots');
    fs.mkdirSync(screenshotDir, { recursive: true });

    for (const vp of ASK_VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto(`${FRONTEND_URL}/ask`, { waitUntil: 'networkidle' });
      await expect(page.locator('body')).toContainText(/ASK\s*(?:—\s*)?by Aman Shandilya/i);

      const bodyText = await page.locator('body').innerText();
      expect(bodyText.toLowerCase()).not.toContain('tinyfish');

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect(overflow, `Horizontal overflow on /ask at ${vp.width}px`).toBeLessThanOrEqual(2);

      await page.screenshot({
        path: path.join(screenshotDir, `ask-${vp.name}.png`),
        fullPage: true,
      });
    }
    expect(errors).toEqual([]);
  });

  test('ASK conversation, Hinglish Auto job, SSE Last-Event-ID, datasets & monitors work zero-key', async ({ request }) => {
    const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD);
    const headers = authHeaders(buyer.access_token);

    // 1. Provider status reports feature flags OFF & deterministic fallback ready
    const provRes = await request.get(`${BACKEND_URL}/api/ask/providers/status`, { headers });
    expect(provRes.status(), await provRes.text()).toBe(200);
    const prov = await provRes.json();
    expect(prov.feature_flags.ASK_OPTIONAL_INTEGRATIONS_ENABLED).toBe(false);
    expect(prov.feature_flags.ASK_MCP_CLIENT_ENABLED).toBe(false);
    expect(prov.feature_flags.ASK_MCP_SERVER_ENABLED).toBe(false);

    // 2. Create conversation & run Hinglish/English Auto job
    const convRes = await request.post(`${BACKEND_URL}/api/ask/conversations`, {
      headers,
      data: { title: 'E2E Basmati Discovery', default_mode: 'auto', default_depth: 'quick' },
    });
    expect(convRes.status(), await convRes.text()).toBe(201);
    const conv = await convRes.json();

    const msgRes = await request.post(`${BACKEND_URL}/api/ask/conversations/${conv.id}/messages`, {
      headers,
      data: {
        content: 'UAE mein genuine basmati rice buyers dhundo',
        mode: 'auto',
        depth: 'quick',
        filters: { country: 'AE', commodity: 'basmati rice', hs_code: '100630' },
        max_records: 5,
      },
    });
    expect(msgRes.status(), await msgRes.text()).toBe(201);
    const msgBody = await msgRes.json();
    const jobId = msgBody.job.id;
    expect(['queued', 'running', 'completed', 'partial']).toContain(msgBody.job.status);

    // Production dispatch is asynchronous. CI runs the same worker process, so
    // wait for the committed job to reach a terminal state before reading its
    // event stream and structured result.
    let jobStatus = msgBody.job.status as string;
    for (let attempt = 0; attempt < 60 && ['queued', 'running'].includes(jobStatus); attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
      const jobRes = await request.get(`${BACKEND_URL}/api/ask/jobs/${jobId}`, { headers });
      expect(jobRes.status(), await jobRes.text()).toBe(200);
      jobStatus = (await jobRes.json()).status;
    }
    expect(['completed', 'partial']).toContain(jobStatus);

    // 3. SSE stream & Last-Event-ID reconnect
    const sseAll = await request.get(`${BACKEND_URL}/api/ask/jobs/${jobId}/events`, { headers });
    expect(sseAll.status()).toBe(200);
    expect(sseAll.headers()['content-type']).toContain('text/event-stream');
    const sseText = await sseAll.text();
    expect(sseText).toContain('id: 1\n');

    const sseResume = await request.get(`${BACKEND_URL}/api/ask/jobs/${jobId}/events`, {
      headers: { ...headers, 'Last-Event-ID': '1' },
    });
    expect(sseResume.status()).toBe(200);
    expect(await sseResume.text()).not.toContain('id: 1\n');

    // 4. Structured results endpoint
    const resJson = await request.get(`${BACKEND_URL}/api/ask/jobs/${jobId}/results`, { headers });
    expect(resJson.status()).toBe(200);
    const results = await resJson.json();
    expect(results).toHaveProperty('answer_markdown');

    // 5. Datasets CRUD & CSV/XLSX/JSON export
    const dsRes = await request.post(`${BACKEND_URL}/api/ask/datasets`, {
      headers,
      data: {
        name: 'E2E Rice Exporters',
        prompt: 'Indian basmati rice exporters',
        schema_fields: [
          { name: 'company_name', type: 'string' },
          { name: 'country', type: 'string' },
        ],
        target_count: 5,
      },
    });
    expect([200, 201]).toContain(dsRes.status());
    const ds = await dsRes.json();

    for (const fmt of ['csv', 'json']) {
      const exp = await request.get(`${BACKEND_URL}/api/ask/datasets/${ds.id}/export?format=${fmt}`, { headers });
      expect(exp.status(), `Dataset export ${fmt} failed`).toBe(200);
    }
    const xlsx = await request.get(`${BACKEND_URL}/api/ask/datasets/${ds.id}/export?format=xlsx`, { headers });
    expect(xlsx.status(), 'Free accounts cannot export XLSX').toBe(402);

    // 6. Monitor CRUD
    const monRes = await request.post(`${BACKEND_URL}/api/ask/monitors`, {
      headers,
      data: {
        name: 'E2E APEDA Monitor',
        target_type: 'topic',
        target_value: 'basmati rice exports india',
        condition_prompt: 'Alert on new policy update',
        cadence_minutes: 60,
        notify_in_app: true,
      },
    });
    expect([200, 201]).toContain(monRes.status());
    const mon = await monRes.json();

    const patchMon = await request.patch(`${BACKEND_URL}/api/ask/monitors/${mon.id}`, {
      headers,
      data: { status: 'paused' },
    });
    expect(patchMon.status()).toBe(200);

    const delMon = await request.delete(`${BACKEND_URL}/api/ask/monitors/${mon.id}`, { headers });
    expect([200, 204]).toContain(delMon.status());
  });
});

test('ASK public lead leaves consent and commodity unknown until the operator supplies them', async ({ page, browserName }, testInfo) => {
  const touch = testInfo.project.use.hasTouch === true;
  const activate = (locator: Locator) => touch ? locator.tap() : locator.click();
  // Browser regression with synthetic API fixtures. No external contact or mail provider.
  const draftPosts: unknown[] = [];
  const mutationPaths: string[] = [];
  const timestamp = '2026-12-01T00:00:00Z';
  const company = 'Synthetic Dubai Produce Trader';
  const email = 'inquiries@trader.example';
  await page.addInitScript(() => localStorage.setItem('agroverse_access_token', 'synthetic-ui-fixture'));
  await page.route((url) => url.origin === new URL(BACKEND_URL).origin && url.pathname.startsWith('/api/'), async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;
    if (req.method() === 'OPTIONS') {
      await route.fulfill({
        status: 204,
        headers: {
          'access-control-allow-origin': new URL(FRONTEND_URL).origin,
          'access-control-allow-headers': req.headers()['access-control-request-headers'] || '*',
          'access-control-allow-methods': 'GET, POST, OPTIONS',
        },
      });
      return;
    }
    let json: unknown = [];
    if (req.method() !== 'GET') {
      mutationPaths.push(pathname);
      if (pathname === '/api/v1/trade-ai/outreach-drafts') draftPosts.push(req.postDataJSON());
      json = { draft_id: 'synthetic-draft' };
    } else if (pathname === '/api/v1/market-workspace') {
      json = {
        filters: { commodity: 'basmati', hs: '100630', origin: 'IN', destination: 'AE', include_demo: false },
        rows: [], compliance: [], disclaimer: 'Synthetic test fixture',
      };
    } else if (pathname === '/api/v1/auth/me') {
      json = {
        user: { id: 'ui-user', email: 'operator@tenant.example', full_name: 'Fixture User' },
        org: { id: 'ui-tenant', name: 'Fixture Tenant', org_type: 'supplier' },
        membership: { role: 'owner' },
      };
    } else if (pathname === '/api/ask/conversations') {
      json = [{
        id: 'fixture-conversation', title: 'Synthetic public lead', default_mode: 'research',
        default_depth: 'quick', created_at: timestamp, updated_at: timestamp,
      }];
    } else if (pathname === '/api/ask/conversations/fixture-conversation/messages') {
      json = [{ id: 'fixture-message', role: 'user', content: 'Find produce companies', job_id: 'fixture-job' }];
    } else if (pathname === '/api/ask/jobs/fixture-job') {
      json = { id: 'fixture-job', status: 'completed', mode: 'research', depth: 'quick', created_at: timestamp };
    } else if (pathname === '/api/ask/jobs/fixture-job/results') {
      json = {
        job: { id: 'fixture-job', status: 'completed', mode: 'research', depth: 'quick', created_at: timestamp },
        discovered_companies: [{
          id: 'fixture-lead', legal_name: company, country_code: 'AE',
          company_type: 'buyer', buyer_activity_status: 'unknown', verification_state: 'discovered',
          contacts: [{ contact_type: 'email', normalized_value: email,
            source_url: 'https://trader.example/contact', notes: 'Published on fetched page (synthetic fixture)' }],
          evidence: [{ field_name: 'business_email', field_value: email, source_type: 'public_web',
            source_url: 'https://trader.example/contact', excerpt: 'Business inquiries: ' + email }],
          categories_json: [], hs_codes_json: [],
        }],
      };
    } else if (pathname.endsWith('/providers/status') || pathname.endsWith('/ai/status')) {
      json = {};
    }
    await route.fulfill({
      json,
      headers: { 'access-control-allow-origin': new URL(FRONTEND_URL).origin },
    });
  });

  await page.goto(`${FRONTEND_URL}/ask?conv=fixture-conversation`);
  if (touch) {
    if (browserName === 'chromium') {
      await expect.poll(() => page.evaluate(() => navigator.maxTouchPoints)).toBeGreaterThan(0);
    }
    // Linux WebKit can report zero hardware touch points with this profile.
    // Observe the actual dispatched touch event rather than simulating support.
    await page.evaluate(() => {
      document.addEventListener('touchstart', () => {
        document.documentElement.dataset.qaTouchSeen = 'true';
      }, { once: true });
    });
  }
  await activate(page.getByText('Research tools and detailed results', { exact: true }));
  await activate(page.getByRole('button', { name: 'Review leads', exact: true }));
  if (touch) await expect(page.locator('html')).toHaveAttribute('data-qa-touch-seen', 'true');
  const lead = page.locator('article').filter({ hasText: company });
  await expect(lead).toContainText(email);
  await activate(lead.getByRole('button', { name: 'Draft Outreach', exact: true })
    .or(lead.getByRole('link', { name: 'Review Outreach', exact: true })));
  // Wait for either the old draft request's completion or the corrected review route.
  await expect(page.getByText(/approval-gated outreach draft created|public email is not proof of opt-in/i).first())
    .toBeVisible();
  expect(draftPosts, 'The ASK lead must not create a draft or assert opt-in').toEqual([]);
  await expect(page).toHaveURL(/\/trade-intelligence#outreach-drafts$/);

  const form = page.locator('#outreach-drafts form');
  const verified = form.getByRole('checkbox', { name: /recipient opt-in verified/i });
  for (const label of ['Recipient Company', 'Opt-in Business Email', 'Product Name', 'HS Code', /Consent Basis/i]) {
    await expect(form.getByLabel(label)).toHaveValue('');
  }
  await expect(verified).not.toBeChecked();
  expect(mutationPaths, 'Opening outreach review must not write anything').toEqual([]);
  if (touch) {
    const warning = page.getByText(/public email is not proof of opt-in/i);
    await warning.scrollIntoViewIfNeeded();
    await expect(warning).toBeInViewport();
    await expect.poll(() => page.evaluate(() =>
      document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )).toBeLessThanOrEqual(2);
    await page.screenshot({ path: testInfo.outputPath('outreach-review-before-action.png') });
  }
  const submit = form.getByRole('button', { name: 'Generate Outreach Draft' });
  await expect(submit).toBeDisabled();
  await form.getByLabel('Recipient Company').fill(company);
  await form.getByLabel('Opt-in Business Email').fill(email);
  await form.getByLabel('Product Name').fill('Fresh synthetic mangoes');
  await form.getByLabel('HS Code').fill('080450');
  await form.getByLabel(/Consent Basis/i).fill('Synthetic opt-in record QA-001');
  await expect(submit).toBeDisabled();
  if (touch) {
    await verified.tap();
    await expect(verified).toBeChecked();
  } else {
    await verified.check();
  }
  await activate(submit);
  await expect.poll(() => draftPosts).toEqual([expect.objectContaining({
    recipient_company: company, recipient_contact: email, product_name: 'Fresh synthetic mangoes',
    hs_code: '080450', consent_basis: 'Synthetic opt-in record QA-001', opt_in_verified: true,
  })]);
  expect(mutationPaths).toEqual(['/api/v1/trade-ai/outreach-drafts']);
});
