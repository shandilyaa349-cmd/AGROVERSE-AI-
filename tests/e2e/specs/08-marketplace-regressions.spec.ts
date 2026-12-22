import { test, expect, type Route } from '@playwright/test';
import { DEMO_PASSWORD, loginUser } from '../helpers/api';

function mockResponse(route: Route, json: unknown, status = 200) {
  return route.fulfill({ status, json, headers: {
    'access-control-allow-origin': '*', 'access-control-allow-headers': 'Authorization,Content-Type,X-Request-ID,Idempotency-Key',
    'access-control-allow-methods': 'GET,POST,PATCH,DELETE,OPTIONS',
  } });
}

const id = '00000000-0000-4000-8000-000000000001';
const product = {
  id, company_id: id, organization_id: 'supplier', title: 'Fixture rice', hs_code: '100630',
  category_slug: 'rice', availability_status: 'in_stock', origin_country: 'IN',
  supplier_name: 'Fixture farm', moq: 1, unit: 'mt', is_demo: true,
};
const company = {
  id, organization_id: 'supplier', company_type: 'supplier', display_name: 'Fixture farm',
  country: 'IN', primary_categories: ['rice'], verification_status: 'verified', is_demo: true,
};

test.use({ serviceWorkers: 'block' });
test.beforeEach(async ({ page }) => {
  await page.route('https://challenges.cloudflare.com/turnstile/**', route => route.fulfill({
    contentType: 'application/javascript',
    body: `window.turnstile = {
      render(el, opts) { opts.callback('fixture-' + opts.action); return 'widget'; },
      reset() {}, remove() {}
    };`,
  }));
  await page.route('**/api/v1/**', route => {
    const path = new URL(route.request().url()).pathname.split('/api/v1/')[1];
    if (['auth/login', 'auth/me', 'auth/refresh', 'auth/logout'].includes(path)) return route.continue();
    const fulfill = (json: unknown) => route.fulfill({ json, headers: {
      'access-control-allow-origin': '*', 'access-control-allow-headers': 'Authorization,Content-Type,X-Request-ID,Idempotency-Key',
      'access-control-allow-methods': 'GET,POST,PATCH,DELETE,OPTIONS',
    } });
    if (route.request().method() === 'OPTIONS') return fulfill({});
    if (path === 'inquiries' && route.request().method() === 'POST') return fulfill({ id: 'new' });
    if (path === 'inquiries') return fulfill([
      { id: 'old', subject: 'Earlier thread', status: 'open' }, { id: 'new', subject: 'New thread', status: 'open' },
    ]);
    if (path === 'inquiries/new/messages') return fulfill([
      { id: 'one', body: 'New inquiry received', created_at: '2026-12-01', sender_org_id: 'buyer' },
    ]);
    if (path === 'companies') return fulfill({ items: [company], total: 1 });
    if (path === 'marketplace/public-discovery') {
      return fulfill({ suppliers: [], products: [], notices: [], status: 'disabled' });
    }
    if (path === 'products') return fulfill({ items: [product], total: 1 });
    if (path === 'products/' + id) return fulfill(product);
    if (path === 'companies/' + id) return fulfill(company);
    if (path === 'auth/recovery/request') return fulfill({ message: 'Recovery requested' });
    return fulfill([]);
  });
});

test('short screens can scroll and dismiss navigation by keyboard', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 350 });
  await page.goto('/');
  const toggle = page.getByRole('navigation', { name: 'Mobile primary navigation' }).getByRole('button', { name: 'More' });
  await toggle.click();
  await expect(page.getByRole('dialog', { name: 'More from AGROVERSE' })).toHaveCSS('overflow-y', 'auto');
  await page.keyboard.press('Escape');
  await expect(toggle).toBeFocused();
  await expect(page.getByRole('dialog', { name: 'More from AGROVERSE' })).not.toBeVisible();
});

test('typing a product name sends one search for the completed phrase', async ({ page }) => {
  const searches: string[] = [];
  page.on('request', request => {
    const url = new URL(request.url());
    const term = url.searchParams.get('q');
    if (url.pathname.endsWith('/products') && term) searches.push(term);
  });
  await page.setViewportSize({ width: 1366, height: 800 });
  await page.goto('/products');
  await expect(page.getByText('1 listing found')).toBeVisible();
  await page.locator('#filter-q').pressSequentially('basmati rice', { delay: 20 });
  await expect(page).toHaveURL(/products\?q=basmati\+rice$/);
  await expect(page.getByText('1 listing found')).toBeVisible();
  expect(searches).toEqual(['basmati rice']);
});

test('catalogue failure leaves supplier cards available', async ({ page }) => {
  await page.route('**/api/v1/products?*', route => mockResponse(route, {}, 503));
  await page.goto('/');
  await expect(page.getByText('Fixture farm')).toBeVisible();
  const recovery = page.getByRole('status').filter({ hasText: 'Service temporarily unavailable' });
  await expect(recovery).toBeVisible();
  await expect(recovery.getByRole('button', { name: 'Retry now' })).toBeVisible();
});

test('invalid public preview leaves marketplace cards available', async ({ page }) => {
  await page.route('**/api/v1/marketplace/public-discovery', route => mockResponse(route, {
    status: 'checked', suppliers: [null], products: [], notices: [],
  }));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Fixture farm' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Featured Agricultural Products' })).toBeVisible();
});

for (const route of ['products', 'companies']) {
  test(route + ' inquiry returns from login and opens the created thread', async ({ page }) => {
    await page.goto('/' + route + '/' + id);
    await page.getByText('Sign In to Send Inquiry').click();
    await page.locator('#login-email').fill('buyer.demo@agroverse.example');
    await page.locator('#login-password').fill(DEMO_PASSWORD!);
    await page.locator('main form button[type=submit]').click();
    await expect(page).toHaveURL(new RegExp('/' + route + '/' + id + '\\?draft=1#inquiry$'));
    await page.locator('#inq-msg').fill('Fixture request for rice');
    await page.getByRole('checkbox', { name: /reviewed and approve sending this inquiry/i }).check();
    const request = page.waitForRequest(req => req.method() === 'POST' && req.url().endsWith('/inquiries'));
    await page.getByRole('button', { name: 'Send Inquiry', exact: true }).click();
    const body = (await request).postDataJSON();
    expect(body.supplier_org_id).toBe('supplier');
    expect(body.product_id).toBe(route === 'products' ? id : undefined);
    if (process.env.E2E_EXPECT_TURNSTILE) expect(body.turnstile_token).toBe('fixture-inquiry');
    await expect(page.getByText('New inquiry received')).toBeVisible();
    await page.getByLabel('Reply message').fill('Private draft');
    await page.getByText('Earlier thread').click();
    await expect(page).toHaveURL(/inquiries\?thread=old$/);
    await expect(page.getByLabel('Reply message')).toHaveValue('');
    await page.reload();
    await expect(page.getByRole('link', { name: /Earlier thread/ })).toHaveAttribute('aria-current', 'page');
    await expect(page.getByText('New inquiry received')).toHaveCount(0);
  });
}

test('password recovery handles verification and announces success', async ({ page }) => {
  await page.goto('/auth/recovery');
  await page.locator('#rec-email').fill('fixture@example.invalid');
  const request = page.waitForRequest(req => req.method() === 'POST' && req.url().endsWith('/recovery/request'));
  await page.getByRole('button', { name: 'Send Recovery Instructions' }).click();
  const body = (await request).postDataJSON();
  if (process.env.E2E_EXPECT_TURNSTILE) expect(body.turnstile_token).toBe('fixture-recovery');
  await expect(page.getByText('Recovery requested')).toBeVisible();
});

test('a delayed response cannot replace a different conversation', async ({ page, request }) => {
  const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD!);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: buyer.access_token, refresh: buyer.refresh_token });
  let unblock!: () => void;
  const blocked = new Promise<void>(resolve => { unblock = resolve; });
  let markStarted!: () => void;
  const started = new Promise<void>(resolve => { markStarted = resolve; });
  await page.route('**/api/v1/inquiries/old/messages', async route => {
    if (route.request().method() === 'OPTIONS') return mockResponse(route, {});
    markStarted();
    await blocked;
    await mockResponse(route, [{ id: 'late', body: 'Previous conversation', created_at: '2026-12-01' }]);
  });
  try {
    await page.goto('/inquiries?thread=old', { waitUntil: 'domcontentloaded' });
    await started;
    await page.getByText('New thread').click();
    await expect(page.getByText('New inquiry received')).toBeVisible();
  } finally {
    unblock();
  }
  await expect(page.getByText('Previous conversation')).toHaveCount(0);
  await page.goBack();
  await expect(page.getByText('Previous conversation')).toBeVisible();
  await expect(page.getByText('New inquiry received')).toHaveCount(0);
});

test('owner can see a pending profile but cannot inquire with themselves', async ({ page, request }) => {
  const buyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD!);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: buyer.access_token, refresh: buyer.refresh_token });
  await page.route('**/api/v1/companies/' + id, route => {
    if (!route.request().headers().authorization) return mockResponse(route, {}, 404);
    return mockResponse(route, { ...company, organization_id: buyer.org.id, verification_status: 'pending' });
  });
  await page.goto('/companies/' + id);
  await expect(page.getByText('This is your own organization.')).toBeVisible();
  await expect(page.locator('#inq-msg')).toHaveCount(0);
});

test('supplier addresses an inquiry to a buyer', async ({ page, request }) => {
  const supplier = await loginUser(request, 'supplier.demo@agroverse.example', DEMO_PASSWORD!);
  await page.addInitScript(({ access, refresh }) => {
    localStorage.setItem('agroverse_access_token', access);
    localStorage.setItem('agroverse_refresh_token', refresh);
  }, { access: supplier.access_token, refresh: supplier.refresh_token });
  await page.route('**/api/v1/companies/' + id, route => mockResponse(route, {
    ...company, organization_id: 'buyer', company_type: 'buyer',
  }));
  await page.goto('/companies/' + id);
  await page.locator('#inq-msg').fill('Fixture offer');
  await page.getByRole('checkbox', { name: /reviewed and approve sending this inquiry/i }).check();
  const sentRequest = page.waitForRequest(req => req.method() === 'POST' && req.url().endsWith('/inquiries'));
  await page.getByRole('button', { name: 'Send Inquiry', exact: true }).click();
  const body = (await sentRequest).postDataJSON();
  expect(body.buyer_org_id).toBe('buyer');
  expect(body.supplier_org_id).toBeUndefined();
});

for (const directory of ['buyers', 'suppliers']) {
  test(directory + ' search starts over from page one', async ({ page }) => {
    const resource = directory === 'buyers' ? 'companies' : 'products';
    await page.route('**/api/v1/' + resource + '?*', route => mockResponse(route, {
      items: [directory === 'buyers' ? company : product], total: 30,
    }));
    await page.goto('/' + directory);
    const second = page.waitForResponse(res => res.url().includes('/' + resource + '?') && new URL(res.url()).searchParams.get('page') === '2');
    await page.getByRole('button', { name: 'Next', exact: true }).click();
    await second;
    const filtered = page.waitForRequest(req => new URL(req.url()).pathname === '/api/v1/' + resource &&
      new URL(req.url()).searchParams.get('q') === 'rice');
    await page.getByLabel('Search ' + directory).fill('rice');
    await page.getByRole('button', { name: 'Search', exact: true }).click();
    expect(new URL((await filtered).url()).searchParams.get('page')).toBe('1');
  });
}
