import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, authHeaders, loginUser } from '../helpers/api';

test.describe('End-to-End Trade Workflow: RFQ -> Quotation -> Messaging -> Order -> Shipment', () => {
  test('agriculture-only enforcement rejects non-ag goods & HS codes with 422', async ({ request }) => {
    const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD);

    const badCategoryRes = await request.post(`${API_BASE}/rfqs`, {
      headers: authHeaders(buyer.access_token),
      data: {
        confirmed: true,
        title: 'Consumer Laptops Bulk',
        category_slug: 'electronics',
        hs_code: '847130',
        destination_country: 'US',
        quantity: 100,
        unit: 'kg',
      },
    });
    expect(badCategoryRes.status()).toBe(422);

    const badHsRes = await request.post(`${API_BASE}/rfqs`, {
      headers: authHeaders(buyer.access_token),
      data: {
        confirmed: true,
        title: 'Disallowed HS under grains',
        category_slug: 'grains',
        hs_code: '847130',
        destination_country: 'US',
        quantity: 1000,
        unit: 'kg',
      },
    });
    expect(badHsRes.status()).toBe(422);
  });

  test('full lifecycle: buyer RFQ -> supplier quote -> inquiry message -> order -> shipment disclaimer', async ({ request }) => {
    const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD);
    const supplier = await loginUser(request, 'supplier.demo@agroverse.example', DEMO_PASSWORD);

    // 1. Buyer creates valid rice RFQ
    const rfqRes = await request.post(`${API_BASE}/rfqs`, {
      headers: authHeaders(buyer.access_token),
      data: {
        confirmed: true,
        title: '1121 Basmati Sella Rice 50 MT',
        category_slug: 'rice',
        hs_code: '100630',
        origin_country_preference: 'IN',
        destination_country: 'IT',
        quantity: 50,
        unit: 'mt',
        target_price_usd: 1180,
        incoterm: 'CIF',
        delivery_timeline: '30 days',
        description: 'Moisture <= 12%, broken <= 1%',
      },
    });
    expect(rfqRes.status(), await rfqRes.text()).toBe(201);
    const rfq = await rfqRes.json();

    // 2. Supplier submits quote
    const quoteRes = await request.post(`${API_BASE}/rfqs/${rfq.id}/quotes`, {
      headers: authHeaders(supplier.access_token),
      data: {
        unit_price_usd: 1165,
        quantity_offered: 50,
        unit: 'mt',
        moq_offered: 25,
        incoterm: 'CIF',
        lead_time_days: 21,
        notes: 'APEDA verified mill lot ready',
      },
    });
    expect(quoteRes.status(), await quoteRes.text()).toBe(201);
    const quote = await quoteRes.json();

    // 3. Buyer and supplier exchange inquiry messages
    const inqRes = await request.post(`${API_BASE}/inquiries`, {
      headers: authHeaders(buyer.access_token),
      data: {
        supplier_org_id: supplier.org.id,
        rfq_id: rfq.id,
        subject: 'Phytosanitary and SGS inspection confirmation',
        initial_message: 'Please confirm phytosanitary certificate availability before dispatch.',
      },
    });
    expect(inqRes.status(), await inqRes.text()).toBe(201);
    const inquiry = await inqRes.json();

    const msgRes = await request.post(`${API_BASE}/inquiries/${inquiry.id}/messages`, {
      headers: authHeaders(supplier.access_token),
      data: { body: 'SGS and phytosanitary certificates will be uploaded prior to dispatch.' },
    });
    expect(msgRes.status(), await msgRes.text()).toBe(201);

    // 4. Buyer accepts quote and creates agreed order record
    const acceptRes = await request.patch(`${API_BASE}/quotes/${quote.id}`, {
      headers: authHeaders(buyer.access_token),
      data: { status: 'accepted', confirmed: true },
    });
    expect(acceptRes.status(), await acceptRes.text()).toBe(200);

    const orderRes = await request.post(`${API_BASE}/orders`, {
      headers: authHeaders(buyer.access_token),
      data: { quote_id: quote.id },
    });
    expect(orderRes.status(), await orderRes.text()).toBe(201);
    const order = await orderRes.json();
    expect(order.is_live_payment_enabled).toBe(false);
    expect(JSON.stringify(order).toLowerCase()).toContain('not active');

    // 5. Supplier records manual shipment milestone
    const shipRes = await request.post(`${API_BASE}/orders/${order.id}/shipments`, {
      headers: authHeaders(supplier.access_token),
      data: {
        record_type: 'document',
        doc_or_milestone_name: 'Phytosanitary Certificate Issued',
        status: 'verified',
        reference_note: 'PHYTO-IN-2026-0091 (manual milestone, no live customs API)',
      },
    });
    expect(shipRes.status(), await shipRes.text()).toBe(201);
  });
});
