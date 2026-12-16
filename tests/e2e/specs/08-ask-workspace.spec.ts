import { test, expect } from '@playwright/test';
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

    for (const fmt of ['csv', 'xlsx', 'json']) {
      const exp = await request.get(`${BACKEND_URL}/api/ask/datasets/${ds.id}/export?format=${fmt}`, { headers });
      expect(exp.status(), `Dataset export ${fmt} failed`).toBe(200);
    }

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
