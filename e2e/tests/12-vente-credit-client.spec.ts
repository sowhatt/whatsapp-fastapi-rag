import { test, expect, login, openTab, uid, apiToken, apiPost, apiGet } from './helpers';
import type { Page, APIRequestContext } from '@playwright/test';

/** Règle métier : en vente à crédit, si le client n'existe pas, on le crée depuis la caisse. */

async function product(request: APIRequestContext, price = 10000, stock = 5) {
  const name = `Crédit ${uid()}`;
  const p = await apiPost(request, await apiToken(request), '/pwa/products', { name, unit: 'unité', price, purchase_price: Math.round(price * 0.6), threshold: 0, stock });
  return p;
}

async function toPayment(page: Page, name: string) {
  await openTab(page, 'sales');
  await page.locator('#expressSearch').fill(name);
  await page.locator('#sales [data-add-product]', { hasText: name }).first().click();
  await page.locator('#expressCartBar').click();
  await page.locator('#expressValidateCart').click();
  await expect(page.locator('#expressPaymentStep')).toBeVisible();
}

async function createCustomerInline(page: Page, name: string, phone: string) {
  await page.locator('#expressNewCustomer').click();
  const dialog = page.locator('dialog.commercial-confirm');
  await expect(dialog).toBeVisible();
  await page.locator('#customerName').fill(name);
  await page.locator('#customerPhone').fill(phone);
  await dialog.locator('button[type=submit]').click();
}

async function confirm(page: Page) {
  await page.locator('#expressCheckout').click();
  await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
  await expect(page.locator('#toast')).toContainText('Vente express enregistrée');
}

const isoDaysFromNow = (days: number) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.toISOString().slice(0, 10);
};

test.describe('Vente à crédit : client créé depuis la caisse', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('nouveau client créé sans quitter la caisse, vente à crédit enregistrée', async ({ page, request }) => {
    const p = await product(request);
    const client = `Client caisse ${uid()}`;
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressChannel').selectOption('credit');
    await createCustomerInline(page, client, '22961234567');
    await expect(page.locator('dialog.commercial-confirm')).toHaveCount(0);
    await expect(page.locator('#expressCustomer option:checked')).toHaveText(client);
    await expect(page.locator('#expressPaymentStep')).toBeVisible();
    await expect(page.locator('#expressChannel')).toHaveValue('credit');
    await expect(page.locator('#expressCustomerInfo')).toContainText('Aucune dette');
    await confirm(page);

    const token = await apiToken(request);
    const c = (await apiGet(request, token, '/pwa/customers') as any[]).find((x) => x.name === client);
    expect(Number((await apiGet(request, token, `/pwa/customers/${c.id}/debt`)).debt)).toBe(10000);
  });

  test('crédit : le téléphone du nouveau client est obligatoire', async ({ page, request }) => {
    const p = await product(request);
    const client = `Sans tel ${uid()}`;
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressChannel').selectOption('credit');
    await createCustomerInline(page, client, '');
    await expect(page.locator('#toast')).toContainText('Téléphone obligatoire');
    await expect(page.locator('dialog.commercial-confirm')).toBeVisible();
    const list = await apiGet(request, await apiToken(request), '/pwa/customers') as any[];
    expect(list.some((x) => x.name === client)).toBe(false);
  });

  test('client déjà existant (même téléphone) : sélectionné, pas de doublon', async ({ page, request }) => {
    const token = await apiToken(request);
    const p = await product(request);
    const client = `Client connu ${uid()}`;
    const phone = `2296${Math.floor(1e6 + Math.random() * 8e6)}`;
    await apiPost(request, token, '/pwa/customers', { name: client, phone });
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressChannel').selectOption('credit');
    await createCustomerInline(page, `Autre orthographe ${uid()}`, `+229 ${phone.slice(3)}`);
    await expect(page.locator('#toast')).toContainText('déjà enregistré');
    await expect(page.locator('#expressCustomer option:checked')).toHaveText(client);
    const list = (await apiGet(request, token, '/pwa/customers') as any[]).filter((x) => String(x.phone || '').replace(/\D/g, '').endsWith(phone.slice(3)));
    expect(list).toHaveLength(1);
  });

  test('la caisse signale la dette et les créances en retard du client', async ({ page, request }) => {
    const token = await apiToken(request);
    const p = await product(request, 5000, 10);
    const client = `Mauvais payeur ${uid()}`;
    const c = await apiPost(request, token, '/pwa/customers', { name: client, phone: '22962222222' });
    // Vente de il y a 40 jours, échéance à 30 jours : en retard aujourd'hui
    await apiPost(request, token, '/pwa/sales', {
      occurred_at: new Date(Date.now() - 40 * 864e5).toISOString(), customer_id: c.id,
      items: [{ product_id: p.id, quantity: 1 }], paid_amount: 0, payment_channel: 'cash',
      due_date: isoDaysFromNow(-10), offline_sale_id: crypto.randomUUID(),
    });
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressChannel').selectOption('credit');
    await page.locator('#expressCustomer').selectOption(String(c.id));
    await expect(page.locator('#expressCustomerInfo')).toContainText(/Dette en cours : 5[\s  .]?000/);
    await expect(page.locator('#expressCustomerInfo')).toContainText('en retard');
  });

  test('échéance dans le passé : refusée à la caisse et par l’API', async ({ page, request }) => {
    const token = await apiToken(request);
    const p = await product(request);
    const c = await apiPost(request, token, '/pwa/customers', { name: `Échéance ${uid()}`, phone: '22963333333' });
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressCustomer').selectOption(String(c.id));
    await page.locator('#expressChannel').selectOption('credit');
    await expect(page.locator('#expressDueDate')).toHaveAttribute('min', /\d{4}-\d{2}-\d{2}/);
    await page.locator('#expressDueDate').fill(isoDaysFromNow(-3));
    await page.locator('#expressCheckout').click();
    await expect(page.locator('#toast')).toContainText('passé');

    const r = await request.post('/pwa/sales', {
      headers: { Authorization: `Bearer ${token}` },
      data: { occurred_at: new Date().toISOString(), customer_id: c.id, items: [{ product_id: p.id, quantity: 1 }],
        paid_amount: 0, payment_channel: 'cash', due_date: isoDaysFromNow(-3), offline_sale_id: crypto.randomUUID() },
    });
    expect(r.status()).toBe(400);
    expect(await r.text()).toContain('échéance');
  });

  test('paiement partiel en Mobile Money avec référence de transaction', async ({ page, request }) => {
    const token = await apiToken(request);
    const p = await product(request, 20000, 3);
    const c = await apiPost(request, token, '/pwa/customers', { name: `MoMo ${uid()}`, phone: '22964444444' });
    const ref = `MP${Date.now()}`;
    await page.reload();
    await toPayment(page, p.name);
    await page.locator('#expressCustomer').selectOption(String(c.id));
    await page.locator('#expressChannel').selectOption('partial');
    await page.locator('#expressPaidAmount').fill('8000');
    await page.locator('#expressDepositChannel').selectOption('mobile_money');
    await expect(page.locator('#expressPaymentReferenceField')).toBeVisible();
    await page.locator('#expressPaymentReference').fill(ref);
    await page.locator('[data-due-days="15"]').click();
    await page.locator('#expressCheckout').click();
    const dialog = page.locator('dialog.commercial-confirm');
    await expect(dialog).toContainText('Mobile Money');
    await expect(dialog).toContainText(ref);
    await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
    await expect(page.locator('#toast')).toContainText('Vente express enregistrée');

    const sale = (await apiGet(request, token, '/pwa/sales') as any[]).find((s) => s.customer_id === c.id);
    expect(Number(sale.remaining_amount)).toBe(12000);
    const payments = await apiGet(request, token, `/pwa/sales/${sale.id}/payments`) as any[];
    expect(payments[0].channel).toBe('mobile_money');
    expect(payments[0].reference).toBe(ref);
    expect(Number((await apiGet(request, token, `/pwa/customers/${c.id}/debt`)).debt)).toBe(12000);
  });
});
