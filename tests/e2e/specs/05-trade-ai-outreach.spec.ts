import { test, expect } from '@playwright/test';
import { API_BASE, DEMO_PASSWORD, authHeaders, loginUser } from '../helpers/api';

test.describe('Trade Intelligence, Zero-Key AI Fallback & Outreach Approval Gate', () => {
  test('zero-key deterministic matching, research job, and manual outreach approval gate', async ({ request }) => {
    const supplier = await loginUser(request, 'spices.demo@agroverse.example', DEMO_PASSWORD);

    // Authorized sources list distinguishes aggregate stats vs contacts
    const srcRes = await request.get(`${API_BASE}/trade-ai/sources`, {
      headers: authHeaders(supplier.access_token),
    });
    expect(srcRes.status(), await srcRes.text()).toBe(200);

    // AI status works with zero API keys
    const aiStatusRes = await request.get(`${API_BASE}/trade-ai/ai/status`, {
      headers: authHeaders(supplier.access_token),
    });
    expect(aiStatusRes.status(), await aiStatusRes.text()).toBe(200);
    const aiStatus = await aiStatusRes.json();
    expect(aiStatus.deterministic_fallback_ready).toBe(true);
    expect(aiStatus.requires_api_key_for_core_flows).toBe(false);

    // Deterministic matching works with zero API keys
    const matchRes = await request.post(`${API_BASE}/trade-ai/match`, {
      headers: authHeaders(supplier.access_token),
      data: {
        category_slug: 'spices',
        hs_code: '091030',
        origin_country: 'IN',
        destination_country: 'DE',
        quantity: 10,
        unit: 'mt',
      },
    });
    expect(matchRes.status(), await matchRes.text()).toBe(200);

    // Research job runs with deterministic fallback when AI keys are absent
    const jobRes = await request.post(`${API_BASE}/trade-ai/research-jobs`, {
      headers: authHeaders(supplier.access_token),
      data: {
        job_type: 'hs_corridor_analysis',
        title: 'India to Germany Turmeric Corridor Analysis',
        category: 'spices',
        hs_code: '091030',
        origin_country: 'IN',
        destination_country: 'DE',
        use_ai_summary: false,
      },
    });
    expect([200, 201, 202]).toContain(jobRes.status());

    // Outreach draft requires explicit manual approval before send
    const draftRes = await request.post(`${API_BASE}/trade-ai/outreach-drafts`, {
      headers: authHeaders(supplier.access_token),
      data: {
        recipient_company: 'Opted-In German Spice Importer GmbH',
        recipient_contact: 'sourcing@german-spices.org',
        channel: 'email',
        consent_basis: 'explicit_directory_opt_in_2026',
        opt_in_verified: true,
        product_name: 'Organic Turmeric Finger',
        hs_code: '091030',
        destination_country: 'DE',
        is_bulk: false,
      },
    });
    expect([200, 201]).toContain(draftRes.status());
    const draft = await draftRes.json();
    expect(['draft', 'pending_approval']).toContain(draft.status);
    expect(draft.manual_approval_required).toBe(true);

    // Sending before approval must fail
    const prematureSend = await request.post(`${API_BASE}/trade-ai/outreach-drafts/${draft.draft_id}/send`, {
      headers: authHeaders(supplier.access_token),
      data: {},
    });
    expect([400, 403, 409, 422]).toContain(prematureSend.status());

    // Explicit approval transitions status and records reviewer
    const approveRes = await request.post(`${API_BASE}/trade-ai/outreach-drafts/${draft.draft_id}/approve`, {
      headers: authHeaders(supplier.access_token),
      data: { action: 'approve', approval_confirmed: true, approval_note: 'Manually verified opt-in' },
    });
    expect(approveRes.status(), await approveRes.text()).toBe(200);
    const approved = await approveRes.json();
    expect(approved.status).toBe('approved');
    expect(approved.approved_by_user_id).toBeTruthy();
  });
});
