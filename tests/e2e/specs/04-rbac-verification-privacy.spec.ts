import { test, expect } from '@playwright/test';
import { API_BASE, authHeaders, loginUser } from '../helpers/api';

test.describe('RBAC, Admin Approval/Denial, Verification Evidence Privacy & Tenant Isolation', () => {
  test('anonymous, buyer, and supplier are denied admin/moderation endpoints', async ({ request }) => {
    const buyer = await loginUser(request, 'buyer.demo@agroverse.example', 'DemoPass#2026!');
    const supplier = await loginUser(request, 'supplier.demo@agroverse.example', 'DemoPass#2026!');

    // Anonymous -> 401
    const anonMod = await request.get(`${API_BASE}/admin/moderation/queue`);
    expect(anonMod.status()).toBe(401);

    // Normal buyer -> 403
    const buyerMod = await request.get(`${API_BASE}/admin/moderation/queue`, {
      headers: authHeaders(buyer.access_token),
    });
    expect(buyerMod.status()).toBe(403);

    // Normal supplier -> 403
    const supMod = await request.get(`${API_BASE}/admin/moderation/queue`, {
      headers: authHeaders(supplier.access_token),
    });
    expect(supMod.status()).toBe(403);

    const buyerAudit = await request.get(`${API_BASE}/admin/audit-logs`, {
      headers: authHeaders(buyer.access_token),
    });
    expect(buyerAudit.status()).toBe(403);

    const buyerQuotas = await request.get(`${API_BASE}/admin/quotas`, {
      headers: authHeaders(buyer.access_token),
    });
    expect(buyerQuotas.status()).toBe(403);
  });

  test('verification evidence upload stays private, denies cross-tenant download, and admin can verify', async ({ request }) => {
    const supplierA = await loginUser(request, 'supplier.demo@agroverse.example', 'DemoPass#2026!');
    const supplierB = await loginUser(request, 'spices.demo@agroverse.example', 'DemoPass#2026!');
    const admin = await loginUser(request, 'admin.demo@agroverse.example', 'DemoPass#2026!');

    // Create verification record
    const verRes = await request.post(`${API_BASE}/verifications`, {
      headers: authHeaders(supplierA.access_token),
      data: {
        verification_type: 'APEDA_ERCMC',
        identifier_value: 'APEDA-RCMC-998877',
        source_name: 'APEDA India',
        source_url: 'https://apeda.gov.in/',
        verification_scope: 'Basmati & Non-Basmati Rice Exports',
      },
    });
    expect(verRes.status(), await verRes.text()).toBe(201);
    const verification = await verRes.json();

    // Upload valid minimal PDF evidence
    const minimalPdf = Buffer.from('%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n', 'utf-8');
    const uploadRes = await request.post(`${API_BASE}/verifications/${verification.id}/evidence`, {
      headers: authHeaders(supplierA.access_token),
      multipart: {
        file: {
          name: 'apeda-certificate.pdf',
          mimeType: 'application/pdf',
          buffer: minimalPdf,
        },
      },
    });
    expect(uploadRes.status(), await uploadRes.text()).toBe(201);
    const evidence = await uploadRes.json();

    // Owner gets short-lived download token and downloads file
    const tokenRes = await request.get(
      `${API_BASE}/verifications/${verification.id}/evidence/${evidence.id}/download-token`,
      { headers: authHeaders(supplierA.access_token) }
    );
    expect(tokenRes.status(), await tokenRes.text()).toBe(200);
    const tokenData = await tokenRes.json();

    const ownDownload = await request.get(`${API_BASE}/files/download/${tokenData.download_token}`, {
      headers: authHeaders(supplierA.access_token),
    });
    expect(ownDownload.status()).toBe(200);

    // Cross-tenant supplier B cannot request token or download using A's token
    const crossTokenRes = await request.get(
      `${API_BASE}/verifications/${verification.id}/evidence/${evidence.id}/download-token`,
      { headers: authHeaders(supplierB.access_token) }
    );
    expect([403, 404]).toContain(crossTokenRes.status());

    const crossDownload = await request.get(`${API_BASE}/files/download/${tokenData.download_token}`, {
      headers: authHeaders(supplierB.access_token),
    });
    expect([401, 403, 404]).toContain(crossDownload.status());

    // Anonymous download denied
    const anonDownload = await request.get(`${API_BASE}/files/download/${tokenData.download_token}`);
    expect(anonDownload.status()).toBe(401);

    // Admin can inspect moderation queue and approve verification with provenance
    const queueRes = await request.get(`${API_BASE}/admin/moderation/queue`, {
      headers: authHeaders(admin.access_token),
    });
    expect(queueRes.status(), await queueRes.text()).toBe(200);

    const approveVerRes = await request.post(`${API_BASE}/admin/moderation/verifications/${verification.id}`, {
      headers: authHeaders(admin.access_token),
      data: {
        status: 'verified',
        review_notes: 'Verified APEDA e-RCMC certificate evidence during QA E2E.',
        verification_scope: 'Basmati & Non-Basmati Rice Exports',
        source_url: 'https://apeda.gov.in/',
      },
    });
    expect(approveVerRes.status(), await approveVerRes.text()).toBe(200);
    const verified = await approveVerRes.json();
    expect(verified.status).toBe('verified');
  });
});
