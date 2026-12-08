import { test, expect } from '@playwright/test';
import { API_BASE, FRONTEND_URL } from '../helpers/api';

test.describe('Discovery, Search Filters, CSV Export & Clean Branding', () => {
  test('homepage renders AGROVERSE AI branding with zero Alibaba strings & loads public catalog', async ({ page, request }) => {
    await page.goto(FRONTEND_URL, { waitUntil: 'networkidle' });
    await expect(page).toHaveTitle(/AGROVERSE/i);

    const bodyText = await page.locator('body').innerText();
    expect(bodyText.toLowerCase()).not.toContain('alibaba');
    expect(bodyText.toLowerCase()).not.toContain('1688.com');

    // Verify categories endpoint returns the 10 agriculture-only categories
    const catRes = await request.get(`${API_BASE}/categories`);
    expect(catRes.status()).toBe(200);
    const categories = await catRes.json();
    const catList = Array.isArray(categories) ? categories : categories.items;
    expect(catList.length).toBeGreaterThanOrEqual(10);

    // Categories, Suppliers, Buyers pages load cleanly
    for (const route of ['/categories', '/suppliers', '/buyers']) {
      await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'networkidle' });
      await expect(page.locator('body')).toBeVisible();
      const text = await page.locator('body').innerText();
      expect(text.length).toBeGreaterThan(50);
    }
  });

  test('product search filters, demo badge/isolation & safe CSV shortlist export', async ({ request, page }) => {
    // Filter by category, origin_country, hs_code, moq, unit, availability, verification_status
    const prodRes = await request.get(
      `${API_BASE}/products?category=rice&origin_country=IN&hs_code=1006&include_demo=true&page=1&page_size=20`
    );
    expect(prodRes.status()).toBe(200);
    const prodData = await prodRes.json();
    expect(prodData).toHaveProperty('items');
    expect(prodData.items.length).toBeGreaterThan(0);

    // Excluding demo fixtures filters out is_demo=true items
    const nonDemoRes = await request.get(`${API_BASE}/products?include_demo=false&page=1&page_size=20`);
    expect(nonDemoRes.status()).toBe(200);
    const nonDemoData = await nonDemoRes.json();
    for (const item of nonDemoData.items || []) {
      expect(item.is_demo).toBe(false);
    }

    // Buyer and supplier discovery endpoints return public approved projections only
    const supRes = await request.get(`${API_BASE}/companies?company_type=supplier&country_code=IN`);
    expect(supRes.status()).toBe(200);
    const supData = await supRes.json();
    for (const company of supData.items || []) {
      expect(company).not.toHaveProperty('password_hash');
      expect(company).not.toHaveProperty('registration_number');
    }

    const buyRes = await request.get(`${API_BASE}/companies?company_type=buyer`);
    expect(buyRes.status()).toBe(200);

    // Safe CSV shortlist export
    const csvRes = await request.get(`${API_BASE}/products/export?category=rice`);
    expect(csvRes.status()).toBe(200);
    expect(csvRes.headers()['content-type']).toContain('text/csv');
    const csvText = await csvRes.text();
    expect(csvText.length).toBeGreaterThan(0);

    // Marketplace/products UI page loads seeded demo products with DEMO badge
    await page.goto(`${FRONTEND_URL}/products`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/DEMO/i);
  });
});
