import { test, expect, type Browser, type Page } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { API_BASE, DEMO_PASSWORD, FRONTEND_URL, authHeaders, loginUser, registerUser } from '../helpers/api';

async function authenticatedPage(browser: Browser, token: string) {
  const page = await browser.newPage();
  await page.addInitScript((access) => localStorage.setItem('agroverse_access_token', access), token);
  return page;
}

function rfqForm(page: Page) {
  return page.locator('form').filter({ has: page.getByRole('heading', { name: 'Create Bulk Agricultural RFQ' }) });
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
  const requests: unknown[] = [];
  buyerPage.on('request', req => {
    if (req.url() === listUrl && req.method() === 'POST') requests.push(req.postDataJSON());
  });

  const openForm = async () => {
    await buyerPage.getByRole('button', { name: 'New Agricultural RFQ' }).click();
    const form = rfqForm(buyerPage);
    await expect(form).toBeVisible();
    return form;
  };
  const fields = ['Category', 'HS Code (must match category)', 'Quantity', 'Unit',
    'Preferred Origin', 'Destination Country', 'Incoterm', 'Delivery Timeline (optional)', 'Who can see this request?'];
  const assertNoDefaults = async (form: ReturnType<typeof rfqForm>) => {
    for (const label of fields) await expect(form.getByLabel(label, {exact: true})).toHaveValue('');
  };

  const fill = async (form: ReturnType<typeof rfqForm>, title: string) => {
    await form.getByLabel('RFQ Title', {exact: true}).fill(title);
    await form.getByLabel('Category', {exact: true}).selectOption('spices');
    await form.getByLabel('HS Code (must match category)').fill('091030');
    await form.getByLabel('Quantity', {exact: true}).fill('500');
    await form.getByLabel('Unit', {exact: true}).selectOption('kg');
    await form.getByLabel('Preferred Origin').selectOption('IN');
    await form.getByLabel('Destination Country').selectOption('GB');
    await form.getByLabel('Incoterm').selectOption('FCA');
    await form.getByLabel(/crop year/i).fill('Synthetic specification: sealed 25 kg bags.');
  };

  const create = async (form: ReturnType<typeof rfqForm>, name: string, shared: boolean) => {
    const received = buyerPage.waitForResponse(r => r.url() === listUrl && r.request().method() === 'POST');
    await form.getByRole('button', { name, exact: true }).click();
    const res = await received;
    expect(res.status(), await res.text()).toBe(201);
    expect(res.request().postDataJSON()).toMatchObject({
      category_slug: 'spices', hs_code: '091030', origin_country_preference: 'IN',
      destination_country: 'GB', quantity: 500, unit: 'kg', incoterm: 'FCA',
      delivery_timeline: null, is_public_to_suppliers: shared,
    });
    return res.json();
  };

  await buyerPage.goto(FRONTEND_URL + '/rfqs');
  const privateForm = await openForm();
  await assertNoDefaults(privateForm);
  const privateTitle = `Synthetic private turmeric RFQ ${tag}`;
  await privateForm.getByLabel('RFQ Title', {exact: true}).fill(privateTitle);
  await privateForm.getByRole('button', { name: 'Save RFQ', exact: true }).click();
  await expect(privateForm).toBeVisible();
  expect(await privateForm.evaluate(node => (node as HTMLFormElement).checkValidity())).toBe(false);
  await fill(privateForm, privateTitle);

  // Entering every commercial field still does not share anything without a choice.
  await privateForm.getByRole('button', { name: 'Save RFQ', exact: true }).click();
  await expect(privateForm).toBeVisible();
  expect(await privateForm.evaluate(node => (node as HTMLFormElement).checkValidity())).toBe(false);
  expect(requests).toHaveLength(0);
  await privateForm.getByLabel('Who can see this request?').selectOption('private');
  const privateRow = await create(privateForm, 'Save RFQ', false);
  expect(privateRow.is_public_to_suppliers).toBe(false);
  await expect(buyerPage.getByRole('link', {name: privateTitle})).toBeVisible();
  await buyerPage.reload();
  const privateCard = buyerPage.locator('article').filter({hasText: privateTitle});
  await expect(privateCard).toContainText('Private RFQ');
  await expect(privateCard).toContainText('HS 091030');
  await expect(privateCard).toContainText('GB');
  await expect(privateCard).toContainText('FCA');

  const { id: privateId } = privateRow;
  for (const account of [supplier, otherBuyer]) {
    const opts = { headers: authHeaders(account.access_token) };
    const list = await request.get(listUrl, opts);
    expect(list.ok()).toBe(true);
    expect((await list.json()).items.map((item: { id: string }) => item.id)).not.toContain(privateId);
    const direct = await request.get(`${listUrl}/${privateId}`, opts);
    expect([403, 404]).toContain(direct.status());
  }
  expect((await request.get(`${listUrl}/${privateId}`)).status()).toBe(401);

  const sharedForm = await openForm();
  await assertNoDefaults(sharedForm);
  const sharedTitle = `Synthetic shared turmeric RFQ ${tag}`;
  await fill(sharedForm, sharedTitle);
  await sharedForm.getByLabel('Who can see this request?').selectOption('suppliers');
  const sharedRow = await create(sharedForm, 'Share RFQ with suppliers', true);
  expect(sharedRow.is_public_to_suppliers).toBe(true);
  expect((await request.get(`${listUrl}/${sharedRow.id}`)).status()).toBe(401);

  await supplierPage.goto(FRONTEND_URL + '/rfqs');
  await supplierPage.getByRole('link', {name: sharedTitle}).click();
  await expect(supplierPage.getByRole('heading', {name: sharedTitle})).toBeVisible();
  await supplierPage.getByLabel('Unit Price (USD / kg)').fill('1.25');
  await supplierPage.getByLabel('Quantity Offered (kg)').fill('500');
  await supplierPage.getByLabel('MOQ (kg)').fill('100');
  await supplierPage.getByLabel('Lead Time (days)').fill('10');
  await supplierPage.getByLabel('Incoterm').selectOption('FCA');
  const quoteNote = 'Synthetic quotation: sealed bags available.';
  await supplierPage.getByPlaceholder('Origin port, grade, packing, validity...').fill(quoteNote);
  const quoted = supplierPage.waitForResponse(r => r.url() === `${listUrl}/${sharedRow.id}/quotes` && r.request().method() === 'POST');
  await supplierPage.getByRole('button', {name: 'Submit Quotation'}).click();
  const quoteRes = await quoted;
  expect(quoteRes.status(), await quoteRes.text()).toBe(201);
  await buyerPage.getByRole('link', {name: sharedTitle}).click();
  await expect(buyerPage.getByText(quoteNote)).toBeVisible();
  await buyerPage.reload();
  await expect(buyerPage.getByText(quoteNote)).toBeVisible();
  expect(requests).toHaveLength(2);
  await buyerPage.close();
  await supplierPage.close();
});
