import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, authHeaders, loginUser, registerUser, uniqueEmail } from '../helpers/api';

test('synthetic supplier onboarding, verification and quotation journey', async ({ request }) => {
  test.setTimeout(180_000);
  const password = 'StrongAgriPass!2026';
  const email = uniqueEmail('journey-supplier');
  await registerUser(request, { email, password, fullName: 'Synthetic Supplier',
    orgName: `Synthetic Rice Supplier ${Date.now()}`, orgType: 'supplier' });
  const supplier = await loginUser(request, email, password);
  const sh = authHeaders(supplier.access_token);
  const buyer = await registerUser(request, { email: uniqueEmail('journey-buyer'), password,
    fullName: 'Synthetic Buyer', orgName: `Synthetic Rice Buyer ${Date.now()}`, orgType: 'buyer' });
  const bh = authHeaders(buyer.access_token);
  const admin = await loginUser(request, 'admin.demo@agroverse.example', DEMO_PASSWORD);

  const profile = await request.put(`${API_BASE}/account-workspace/onboarding?complete=true`, { headers: sh,
    data: { step: 4, focus: 'supplier', business_name: 'Synthetic Rice Supplier', country: 'IN',
      commodities: ['rice'], markets: ['AE'] } });
  expect(profile.status()).toBe(200);
  const verification = await request.post(`${API_BASE}/verifications`, { headers: sh, data: {
    verification_type: 'APEDA_ERCMC', identifier_value: 'SYNTHETIC-QA', source_name: 'Synthetic QA',
    verification_scope: 'Synthetic rice export fixture' } });
  expect(verification.status()).toBe(201);
  const v = await verification.json();
  const evidence = await request.post(`${API_BASE}/verifications/${v.id}/evidence`, { headers: sh, multipart: {
    file: { name: 'synthetic.pdf', mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n') } } });
  expect(evidence.status()).toBe(201);
  const review = await request.post(`${API_BASE}/admin/moderation/verifications/${v.id}`, {
    headers: authHeaders(admin.access_token), data: { status: 'verified',
      review_notes: 'Synthetic fixture reviewed locally', verification_scope: 'Synthetic rice export fixture' } });
  expect(review.status()).toBe(200);
  const listing = await request.post(`${API_BASE}/products`, { headers: sh, data: {
    title: 'Synthetic Supplier Journey Basmati', category_slug: 'rice', hs_code: '100630',
    origin_country: 'IN', moq: 20, unit: 'mt', price_min_usd: 1000, destination_markets: ['AE'] } });
  expect(listing.status()).toBe(201);
  const product = await listing.json();
  if (product.moderation_status === 'pending') {
    const approval = await request.post(`${API_BASE}/admin/moderation/products/${product.id}`, {
      headers: authHeaders(admin.access_token), data: { status: 'approved', review_notes: 'Synthetic QA' } });
    expect(approval.status()).toBe(200);
  }
  const rfq = await request.post(`${API_BASE}/rfqs`, { headers: bh, data: { confirmed: true,
    title: 'Synthetic supplier journey rice', category_slug: 'rice', hs_code: '100630',
    origin_country_preference: 'IN', destination_country: 'AE', quantity: 100, unit: 'mt', incoterm: 'FOB' } });
  expect(rfq.status()).toBe(201);
  const r = await rfq.json();
  const matches = await request.get(`${API_BASE}/rfqs?q=Synthetic%20supplier%20journey%20rice`, { headers: sh });
  expect(matches.status()).toBe(200);
  expect((await matches.json()).items.some((item: { id: string }) => item.id === r.id)).toBeTruthy();
  const quote = await request.post(`${API_BASE}/rfqs/${r.id}/quotes`, { headers: sh, data: {
    unit_price_usd: 1000, quantity_offered: 100, unit: 'mt', moq_offered: 20, incoterm: 'FOB', lead_time_days: 21 } });
  expect(quote.status()).toBe(201);
  const q = await quote.json();
  const accept = await request.patch(`${API_BASE}/quotes/${q.id}`, { headers: bh, data: { status: 'accepted', confirmed: true } });
  expect(accept.status()).toBe(200);
  const order = await request.post(`${API_BASE}/orders`, { headers: bh, data: { quote_id: q.id } });
  expect(order.status()).toBe(201);
  const o = await order.json();
  const milestone = await request.post(`${API_BASE}/orders/${o.id}/shipments`, { headers: sh, data: {
    record_type: 'shipment', doc_or_milestone_name: 'Synthetic dispatch', status: 'pending', reference_note: 'Manual QA' } });
  expect(milestone.status()).toBe(201);
  const notifications = await request.get(`${API_BASE}/notifications`, { headers: sh });
  expect(notifications.status()).toBe(200);
  expect(Array.isArray(await notifications.json())).toBeTruthy();
  const outsider = await registerUser(request, { email: uniqueEmail('journey-outsider'), password,
    fullName: 'Synthetic Outsider', orgName: `Synthetic Other ${Date.now()}`, orgType: 'buyer' });
  expect([403, 404]).toContain((await request.get(`${API_BASE}/orders/${o.id}`, {
    headers: authHeaders(outsider.access_token) })).status());
});
