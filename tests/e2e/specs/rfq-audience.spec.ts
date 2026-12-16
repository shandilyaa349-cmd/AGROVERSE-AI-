import { test, expect, type Browser, type Page } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { API_BASE, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser, registerUser } from '../helpers/api';

async function authenticatedPage(browser: Browser, token: string) {
  const page = await browser.newPage();
  await page.addInitScript((access) => localStorage.setItem('agroverse_access_token', access), token);
  return page;
}

function rfqComposer(page: Page) {
  return page.getByRole('region', { name: 'RFQ composer' });
}

test('buyers choose RFQ details and audience before a supplier can see and quote', async ({ browser, request }) => {
  const tag = randomUUID().slice(0, 8);
  const owner = await registerUser(request, {
    email: `rfq-owner-${tag}@agrotest.example`, password: `FixtureQA!${tag}12`,
    fullName: 'Synthetic RFQ Owner', orgName: `Fixture Buy Desk ${tag}`, orgType: 'buyer',
  });
  const otherBuyer = await loginUser(request, 'buyer.demo@agroverse.example', DEMO_PASSWORD!);
  const supplier = await loginUser(request, 'supplier.demo@agroverse.example', DEMO_PASSWORD!);
  const buyerPage = await authenticatedPage(browser, owner.access_token);
  const supplierPage = await authenticatedPage(browser, supplier.access_token);
  const listUrl = `${API_BASE}/rfqs`;
  const draftUrl = `${API_BASE}/rfq-drafts`;
  const drafts: unknown[] = [];
  buyerPage.on('request', req => {
    if (req.url() === draftUrl && req.method() === 'POST') drafts.push(req.postDataJSON());
  });

  const openForm = async () => {
    await buyerPage.getByRole('button', { name: 'New Agricultural RFQ' }).click();
    const composer = rfqComposer(buyerPage);
    await expect(composer).toBeVisible();
    return composer;
  };
  const fill = async (composer: ReturnType<typeof rfqComposer>, title: string) => {
    await composer.getByLabel('RFQ title', { exact: true }).fill(title);
    await composer.getByLabel('Commodity category').selectOption('spices');
    await composer.getByLabel('HS Code', { exact: true }).fill('091030');
    await composer.getByLabel('Specifications').fill('Synthetic specification: sealed 25 kg bags.');
    await composer.getByRole('button', { name: 'Continue' }).click();
    await composer.getByLabel('Quantity', { exact: true }).fill('500');
    await composer.getByLabel('Unit', { exact: true }).selectOption('kg');
    await composer.getByLabel('Preferred origin').selectOption('IN');
    await composer.getByLabel('Destination country').selectOption('GB');
    await composer.getByLabel('Trade term').selectOption('FCA');
    await composer.getByLabel('Delivery date').fill('2099-06-15');
    await composer.getByRole('button', { name: 'Continue' }).click();
  };
  const publish = async (composer: ReturnType<typeof rfqComposer>, shared: boolean) => {
    await composer.getByLabel('Who can see this request?').selectOption(shared ? 'suppliers' : 'private');
    await composer.getByLabel('I have reviewed these terms and approve publishing.').check();
    const received = buyerPage.waitForResponse(r =>
      r.url().startsWith(draftUrl + '/') && r.url().endsWith('/publish') && r.request().method() === 'POST');
    await composer.getByRole('button', { name: 'Publish RFQ' }).click();
    const res = await received;
    expect(res.status(), await res.text()).toBe(200);
    const body = await res.json();
    expect(body).toMatchObject({
      category_slug: 'spices', hs_code: '091030', origin_country_preference: 'IN',
      destination_country: 'GB', unit: 'kg', incoterm: 'FCA', is_public_to_suppliers: shared,
    });
    expect(Number(body.quantity)).toBe(500);
    expect(drafts.at(-1)).toMatchObject({ is_public_to_suppliers: shared });
    return body;
  };

  await buyerPage.goto(FRONTEND_URL + '/rfqs');
  const privateForm = await openForm();
  await expect(privateForm.getByLabel('RFQ title', { exact: true })).toHaveValue('');
  await expect(privateForm.getByLabel('Commodity category')).toHaveValue('');
  await expect(privateForm.getByRole('button', { name: 'Publish RFQ' })).toHaveCount(0);
  const privateTitle = `Synthetic private turmeric RFQ ${tag}`;
  await fill(privateForm, privateTitle);
  await expect(privateForm.getByRole('button', { name: 'Publish RFQ' })).toBeDisabled();
  expect(drafts).toHaveLength(0);
  const privateRow = await publish(privateForm, false);
  await expect(buyerPage.getByRole('link', { name: privateTitle })).toBeVisible();
  await buyerPage.reload();
  const privateCard = buyerPage.locator('article').filter({ hasText: privateTitle });
  await expect(privateCard).toContainText('HS 091030');
  await expect(privateCard).toContainText('FCA');

  for (const account of [supplier, otherBuyer]) {
    const opts = { headers: authHeaders(account.access_token) };
    const list = await request.get(listUrl, opts);
    expect(list.ok()).toBe(true);
    expect((await list.json()).items.map((item: { id: string }) => item.id)).not.toContain(privateRow.id);
    const direct = await request.get(`${listUrl}/${privateRow.id}`, opts);
    expect([403, 404]).toContain(direct.status());
  }
  expect((await request.get(`${listUrl}/${privateRow.id}`)).status()).toBe(401);

  const sharedForm = await openForm();
  const sharedTitle = `Synthetic shared turmeric RFQ ${tag}`;
  await fill(sharedForm, sharedTitle);
  const sharedRow = await publish(sharedForm, true);
  expect((await request.get(`${listUrl}/${sharedRow.id}`)).status()).toBe(401);

  await supplierPage.goto(FRONTEND_URL + '/rfqs');
  await supplierPage.getByRole('link', { name: sharedTitle }).click();
  await expect(supplierPage.getByRole('heading', { name: sharedTitle })).toBeVisible();
  await supplierPage.getByLabel('Unit price / kg').fill('1.25');
  await supplierPage.getByLabel('Quantity Offered (kg)').fill('500');
  await supplierPage.getByLabel('MOQ (kg)').fill('100');
  await supplierPage.getByLabel('Lead Time (days)').fill('10');
  await supplierPage.getByLabel('Incoterm').selectOption('FCA');
  await supplierPage.getByLabel('Valid until').fill('2099-06-15');
  const quoteNote = 'Synthetic quotation: sealed bags available.';
  await supplierPage.getByLabel('Additional quotation notes').fill(quoteNote);
  const quoted = supplierPage.waitForResponse(r => r.url() === `${listUrl}/${sharedRow.id}/quotes` && r.request().method() === 'POST');
  await supplierPage.getByRole('button', { name: 'Submit Quotation' }).click();
  const quoteRes = await quoted;
  expect(quoteRes.status(), await quoteRes.text()).toBe(201);
  await buyerPage.getByRole('link', { name: sharedTitle }).click();
  await expect(buyerPage.getByText(quoteNote)).toBeVisible();
  await buyerPage.reload();
  await expect(buyerPage.getByText(quoteNote)).toBeVisible();
  expect(drafts).toHaveLength(2);
  await buyerPage.close();
  await supplierPage.close();
});
