import { test, expect } from '@playwright/test';
import { API_BASE, BACKEND_URL, DEMO_PASSWORD, authHeaders, loginUser } from '../helpers/api';

test.describe('V2.5 ASK Security, SSRF, Tenant Isolation & Section 7 Integrations', () => {
  test('blocks SSRF targets on browser/fetch & isolates ASK resources across tenants', async ({ request }) => {
    const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD);
    const supplier = await loginUser(request, 'supplier.demo@agroverse.example', DEMO_PASSWORD);
    const buyerHeaders = authHeaders(buyer.access_token);
    const supplierHeaders = authHeaders(supplier.access_token);

    // Anonymous denied on /api/ask/* and /api/v1/integrations/*
    expect((await request.get(`${BACKEND_URL}/api/ask/conversations`)).status()).toBe(401);
    expect((await request.get(`${API_BASE}/integrations`)).status()).toBe(401);

    // SSRF blocked for loopback, RFC1918, and cloud metadata IP
    for (const badUrl of [
      'http://127.0.0.1:8001/health',
      'http://10.0.0.1/internal',
      'http://169.254.169.254/latest/meta-data/',
    ]) {
      const ssrf = await request.post(`${BACKEND_URL}/api/ask/browser/sessions`, {
        headers: buyerHeaders,
        data: { start_url: badUrl, timeout_minutes: 15 },
      });
      expect([400, 403, 422], `Expected SSRF block for ${badUrl}`).toContain(ssrf.status());
    }

    // Create conversation as buyer & verify supplier cannot access it
    const convRes = await request.post(`${BACKEND_URL}/api/ask/conversations`, {
      headers: buyerHeaders,
      data: { title: 'Tenant Isolation Check', default_mode: 'auto', default_depth: 'quick' },
    });
    expect(convRes.status()).toBe(201);
    const conv = await convRes.json();

    const crossConv = await request.get(`${BACKEND_URL}/api/ask/conversations/${conv.id}/messages`, {
      headers: supplierHeaders,
    });
    expect([403, 404]).toContain(crossConv.status());

    // Vault secret creation never exposes plaintext back & is tenant-isolated
    const vaultRes = await request.post(`${BACKEND_URL}/api/ask/vault`, {
      headers: buyerHeaders,
      data: {
        name: 'e2e_portal_cred',
        secret_value: 'super-secret-value-never-return',
        domain_scope: 'apeda.gov.in',
      },
    });
    expect([200, 201]).toContain(vaultRes.status());
    const vaultItem = await vaultRes.json();
    expect(JSON.stringify(vaultItem)).not.toContain('super-secret-value-never-return');

    const vaultList = await request.get(`${BACKEND_URL}/api/ask/vault`, { headers: buyerHeaders });
    expect(vaultList.status()).toBe(200);
    expect(await vaultList.text()).not.toContain('super-secret-value-never-return');

    const crossVaultDel = await request.delete(`${BACKEND_URL}/api/ask/vault/${vaultItem.id}`, {
      headers: supplierHeaders,
    });
    expect([403, 404]).toContain(crossVaultDel.status());
  });

  test('Section 7 integrations catalog lists items disabled/not_configured by default with zero fake connected states', async ({ request }) => {
    const admin = await loginUser(request, 'admin.demo@agroverse.example', DEMO_PASSWORD);
    const headers = authHeaders(admin.access_token);

    const catRes = await request.get(`${API_BASE}/integrations/catalog`, { headers });
    expect(catRes.status(), await catRes.text()).toBe(200);
    const catalog = await catRes.json();
    expect(Array.isArray(catalog)).toBe(true);
    expect(catalog.length).toBeGreaterThanOrEqual(1);

    const instRes = await request.get(`${API_BASE}/integrations`, { headers });
    expect(instRes.status()).toBe(200);
    const instances = await instRes.json();
    for (const inst of instances) {
      // External integrations must not claim connected when ASK_OPTIONAL_INTEGRATIONS_ENABLED=false
      if (inst.integration_type !== 'local_model') {
        expect(inst.status).not.toBe('connected');
      }
    }
  });
});
