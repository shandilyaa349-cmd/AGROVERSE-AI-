import { test, expect } from '@playwright/test';
import { API_BASE, BACKEND_URL, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser, registerUser, uniqueEmail } from '../helpers/api';

test('synthetic India to UAE sourcing journey and tenant isolation', async ({ request, page }) => {
  test.setTimeout(180_000);
  const password = 'StrongAgriPass!2026';
  const email = uniqueEmail('release-buyer');
  await registerUser(request, { email, password, fullName: 'Synthetic Buyer',
    orgName: `Synthetic UAE Buyer ${Date.now()}`, orgType: 'buyer', countryCode: 'AE' });
  const login = await request.post(`${API_BASE}/auth/login`, { data: { email, password } });
  expect(login.status()).toBe(200);
  const buyer = await login.json();
  const bh = authHeaders(buyer.access_token);
  const supplier = await loginUser(request, 'supplier.demo@agroverse.example', DEMO_PASSWORD);
  const second = await loginUser(request, 'spices.demo@agroverse.example', DEMO_PASSWORD);
  const outsider = await registerUser(request, { email: uniqueEmail('release-outsider'), password,
    fullName: 'Synthetic Outsider', orgName: `Synthetic Other ${Date.now()}`, orgType: 'buyer' });
  const oh = authHeaders(outsider.access_token);

  const upload = await request.post(`${BACKEND_URL}/api/ask/documents`, { headers: bh, multipart: {
    file: { name: 'synthetic-basmati.txt', mimeType: 'text/plain',
      buffer: Buffer.from('Synthetic fixture. Indian basmati rice: 100 tonnes. Destination UAE. FOB Mumbai.') },
  } });
  expect(upload.status()).toBe(201);
  const doc = await upload.json();
  const convRes = await request.post(`${BACKEND_URL}/api/ask/conversations`, { headers: bh,
    data: { title: 'Synthetic India UAE rice' } });
  expect(convRes.status()).toBe(201);
  const conv = await convRes.json();
  async function ask(content: string, attachments: object[] = []) {
    const message = await request.post(`${BACKEND_URL}/api/ask/conversations/${conv.id}/messages`, { headers: bh,
      data: { content, mode: 'auto', depth: 'quick', attachments } });
    expect(message.status()).toBe(201);
    const job = (await message.json()).job;
    await expect.poll(async () => {
      const res = await request.get(`${BACKEND_URL}/api/ask/jobs/${job.id}`, { headers: bh });
      return (await res.json()).status;
    }, { timeout: 90_000 }).toMatch(/^(completed|partial)$/);
    const result = await request.get(`${BACKEND_URL}/api/ask/jobs/${job.id}/results`, { headers: bh });
    expect(result.status()).toBe(200);
    return { job, result: await result.json() };
  }
  const first = await ask('What quantity and destination are in the synthetic document?',
    [{ document_id: doc.id, name: 'synthetic-basmati.txt' }]);
  expect(first.result.document_citations.some((c: { document_id: string }) => c.document_id === doc.id)).toBeTruthy();
  const report = await request.get(`${BACKEND_URL}/api/ask/jobs/${first.job.id}/report.pdf`, { headers: bh });
  expect(report.status()).toBe(200);
  expect((await report.body()).subarray(0, 4).toString()).toBe('%PDF');
  const follow = await ask('What is the delivery term?');
  expect(follow.result.document_citations.some((c: { document_id: string }) => c.document_id === doc.id)).toBeTruthy();
  expect([403, 404]).toContain((await request.get(`${BACKEND_URL}/api/ask/documents/${doc.id}/chunks`, { headers: oh })).status());

  const listing = await request.post(`${API_BASE}/products`, { headers: authHeaders(second.access_token), data: {
    title: 'Synthetic Basmati Rice UAE QA', category_slug: 'rice', hs_code: '100630', origin_country: 'IN',
    moq: 20, unit: 'mt', price_min_usd: 1000, destination_markets: ['AE'],
  } });
  expect(listing.status()).toBe(201);
  const product = await listing.json();
  if (product.moderation_status === 'pending') {
    const admin = await loginUser(request, 'admin.demo@agroverse.example', DEMO_PASSWORD);
    const approved = await request.post(`${API_BASE}/admin/moderation/products/${product.id}`, {
      headers: authHeaders(admin.access_token), data: { status: 'approved', review_notes: 'Synthetic QA fixture' },
    });
    expect(approved.status()).toBe(200);
  }
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: buyer.access_token, refresh: buyer.refresh_token });
  await page.goto(`${FRONTEND_URL}/suppliers?q=basmati&demo=true`, { waitUntil: 'networkidle' });
  const original = page.locator('.finder-card').filter({ hasText: '1121 Sella Basmati Rice' });
  const alternate = page.locator('.finder-card').filter({ hasText: 'Synthetic Basmati Rice UAE QA' });
  await original.getByRole('button', { name: 'Compare supplier' }).click();
  await alternate.getByRole('button', { name: 'Compare supplier' }).click();
  await expect(page.getByRole('region', { name: 'Supplier comparison' }).or(page.locator('.finder-comparison'))).toBeVisible();
  await alternate.getByRole('button', { name: 'Save listing' }).click();
  await expect(page.getByText(/saved to your shortlist/i)).toBeVisible();
  await page.goto(`${FRONTEND_URL}/shortlist`, { waitUntil: 'networkidle' });
  await expect(page.getByText('Synthetic Basmati Rice UAE QA').first()).toBeVisible();
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: /Export Shortlist CSV/ }).click();
  expect((await downloadPromise).suggestedFilename()).toMatch(/\.csv$/i);

  const rfqRes = await request.post(`${API_BASE}/rfqs`, { headers: bh, data: { confirmed: true,
    title: 'Synthetic India UAE basmati 100 MT', category_slug: 'rice', hs_code: '100630',
    origin_country_preference: 'IN', destination_country: 'AE', quantity: 100, unit: 'mt', incoterm: 'FOB' } });
  expect(rfqRes.status()).toBe(201);
  const rfq = await rfqRes.json();
  const quoteRes = await request.post(`${API_BASE}/rfqs/${rfq.id}/quotes`, { headers: authHeaders(supplier.access_token),
    data: { unit_price_usd: 1000, quantity_offered: 100, unit: 'mt', moq_offered: 25, incoterm: 'FOB', lead_time_days: 21 } });
  expect(quoteRes.status()).toBe(201);
  const quote = await quoteRes.json();
  const alternative = await request.post(`${API_BASE}/rfqs/${rfq.id}/quotes`, { headers: authHeaders(second.access_token),
    data: { unit_price_usd: 1050, quantity_offered: 100, unit: 'mt', moq_offered: 20, incoterm: 'FOB', lead_time_days: 25 } });
  expect(alternative.status()).toBe(201);
  const inquiry = await request.post(`${API_BASE}/inquiries`, { headers: bh, data: {
    supplier_org_id: supplier.org.id, rfq_id: rfq.id, subject: 'Synthetic rice specifications', initial_message: 'Please confirm the grade.' } });
  expect(inquiry.status()).toBe(201);
  const thread = await inquiry.json();
  const reply = await request.post(`${API_BASE}/inquiries/${thread.id}/messages`, {
    headers: authHeaders(supplier.access_token), data: { body: 'Synthetic grade confirmed.' } });
  expect(reply.status()).toBe(201);
  expect([403, 404]).toContain((await request.get(`${API_BASE}/inquiries/${thread.id}/messages`, { headers: oh })).status());
  await page.goto(`${FRONTEND_URL}/rfqs/${rfq.id}`, { waitUntil: 'networkidle' });
  await expect(page.getByRole('heading', { name: /Side-by-Side Quote Comparison \(2\)/ })).toBeVisible();
  const accepted = await request.patch(`${API_BASE}/quotes/${quote.id}`, { headers: bh, data: { status: 'accepted', confirmed: true } });
  expect(accepted.status()).toBe(200);
  const orderRes = await request.post(`${API_BASE}/orders`, { headers: bh, data: { quote_id: quote.id } });
  expect(orderRes.status()).toBe(201);
  const order = await orderRes.json();
  const milestone = await request.post(`${API_BASE}/orders/${order.id}/shipments`, { headers: authHeaders(supplier.access_token),
    data: { record_type: 'shipment', doc_or_milestone_name: 'Synthetic port dispatch', status: 'pending', reference_note: 'Manual QA entry' } });
  expect(milestone.status()).toBe(201);
  expect([403, 404]).toContain((await request.get(`${API_BASE}/orders/${order.id}`, { headers: oh })).status());
  expect([403, 404]).toContain((await request.get(`${BACKEND_URL}/api/ask/conversations/${conv.id}/messages`, { headers: oh })).status());
});
