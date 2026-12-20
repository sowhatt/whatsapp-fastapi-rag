import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet } from './helpers';
import type { APIRequestContext, Page } from '@playwright/test';

/**
 * Lot F : achats et dettes fournisseurs.
 * R5 : l'annulation d'un achat payé trace l'argent à récupérer auprès du fournisseur.
 * R6 : date d'achat facultative (occurred_at), jamais dans le futur.
 * Dette fournisseur exacte malgré des opérations simultanées.
 */

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

function isoDay(offsetDays: number) {
  return new Date(Date.now() + offsetDays * 86_400_000).toISOString().slice(0, 10);
}

function localDay(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

async function setup(request: APIRequestContext, token: string) {
  const product = await apiPost(request, token, '/pwa/products', {
    name: `LotF ${uid()}`, unit: 'unité', price: 3000, purchase_price: 1000, threshold: 0, stock: 0,
  });
  const supplier = await apiPost(request, token, '/pwa/suppliers', { name: `Fourn LotF ${uid()}`, phone: '22966000000' });
  return { product, supplier };
}

function body(productId: number, supplierId: number, extra: Record<string, unknown> = {}) {
  return {
    idempotency_key: `lotf-${uid()}-${uid()}`,
    supplier_id: supplierId,
    items: [{ product_id: productId, quantity: 1, unit_cost: 1000 }],
    paid_amount: 0,
    payment_channel: 'cash',
    due_date: isoDay(10),
    original_currency: 'XOF',
    exchange_rate: null,
    ...extra,
  };
}

async function supplierDebt(request: APIRequestContext, token: string, id: number) {
  const s = (await apiGet(request, token, '/pwa/suppliers') as any[]).find((x) => x.id === id);
  return Number(s.debt);
}

test.describe('Lot F : achats et dettes fournisseurs (API)', () => {
  test('R5 : annuler un achat partiellement payé → montant à récupérer auprès du fournisseur', async ({ request }) => {
    const token = await apiToken(request);
    const { product, supplier } = await setup(request, token);
    const purchase = await apiPost(request, token, '/pwa/v2/purchases',
      body(product.id, supplier.id, { items: [{ product_id: product.id, quantity: 10, unit_cost: 1000 }], paid_amount: 3000 }));
    expect(purchase.refundable_amount).toBe(0);
    expect(await supplierDebt(request, token, supplier.id)).toBe(7000);

    const cancelled = await apiPost(request, token, `/pwa/purchases/${purchase.id}/cancel`, { reason: 'Marchandise refusée' });
    expect(cancelled.status).toBe('cancelled');
    expect(cancelled.refundable_amount).toBe(3000);
    expect(await supplierDebt(request, token, supplier.id)).toBe(0);
    const listed = (await apiGet(request, token, '/pwa/purchases') as any[]).find((p) => p.id === purchase.id);
    expect(listed.refundable_amount).toBe(3000);
  });

  test('R6 : achat daté de la veille accepté (propriétaire), date future refusée', async ({ request }) => {
    const token = await apiToken(request);
    const { product, supplier } = await setup(request, token);
    const yesterday = new Date(Date.now() - 86_400_000).toISOString();
    const p = await apiPost(request, token, '/pwa/v2/purchases',
      body(product.id, supplier.id, { paid_amount: 1000, due_date: null, occurred_at: yesterday }));
    expect(Math.abs(Date.parse(p.created_at.endsWith('Z') || p.created_at.includes('+') ? p.created_at : p.created_at + 'Z') - Date.parse(yesterday))).toBeLessThan(2000);

    // Propriétaire : antidater de 10 jours est permis (purchase.backdate).
    const old = await request.post('/pwa/v2/purchases', { headers: auth(token),
      data: body(product.id, supplier.id, { paid_amount: 1000, due_date: null, occurred_at: new Date(Date.now() - 10 * 86_400_000).toISOString() }) });
    expect(old.status()).toBe(200);

    const future = await request.post('/pwa/v2/purchases', { headers: auth(token),
      data: body(product.id, supplier.id, { paid_amount: 1000, due_date: null, occurred_at: new Date(Date.now() + 3_600_000).toISOString() }) });
    expect(future.status()).toBe(422);
  });

  test('dette fournisseur exacte : 10 achats à crédit simultanés puis 10 règlements simultanés', async ({ request }) => {
    const token = await apiToken(request);
    const { product, supplier } = await setup(request, token);
    const purchases = await Promise.all(Array.from({ length: 10 }, (_, i) =>
      apiPost(request, token, '/pwa/v2/purchases',
        body(product.id, supplier.id, { items: [{ product_id: product.id, quantity: 1, unit_cost: 1000 + i }] }))));
    const expected = purchases.reduce((n, p) => n + Number(p.total_amount), 0);
    expect(expected).toBe(10_045);
    expect(await supplierDebt(request, token, supplier.id)).toBe(expected);

    await Promise.all(purchases.map((p) => apiPost(request, token, '/pwa/supplier-payments', {
      idempotency_key: `lotf-pay-${uid()}-${uid()}`, purchase_id: p.id, supplier_id: supplier.id, amount: 500, channel: 'cash',
    })));
    expect(await supplierDebt(request, token, supplier.id)).toBe(expected - 5000);
  });
});

async function openPurchase(page: Page) {
  await openMore(page, 'purchases');
  await page.locator('#purchaseOpenProductsBtn').click();
  await expect(page.locator('#purchaseProductEditor')).toBeVisible();
}

test.describe('Lot F : écran Achats', () => {
  test('date d’achat : « Aujourd’hui » par défaut, achat saisi pour la veille', async ({ page, request }) => {
    const token = await apiToken(request);
    const { product, supplier } = await setup(request, token);
    await login(page);
    await openPurchase(page);
    await expect(page.locator('#purchaseDate')).toHaveValue(localDay(new Date()));

    await page.locator('#purchaseProductSearch').fill(product.name);
    const value = await page.locator('#purchaseProduct option', { hasText: product.name }).first().getAttribute('value');
    await page.locator('#purchaseProduct').selectOption(value!);
    await page.locator('#purchaseQty').fill('2');
    await page.locator('#purchaseUnitCost').fill('1000');
    await page.locator('#purchaseAddLineBtn').click();
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await page.locator('#purchaseSupplier').selectOption(String(supplier.id));
    const yesterday = localDay(new Date(Date.now() - 86_400_000));
    await page.locator('#purchaseDate').fill(yesterday);
    await page.locator('#purchaseSubmitBtn').click();
    const dialog = page.locator('dialog.commercial-confirm');
    if (await dialog.waitFor({ timeout: 3000 }).then(() => true, () => false)) {
      await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
    }

    let created: any;
    await expect.poll(async () => {
      created = (await apiGet(request, token, '/pwa/purchases') as any[]).find((p) => p.supplier_id === supplier.id);
      return Boolean(created);
    }, { timeout: 15_000 }).toBe(true);
    const at = created.created_at.endsWith('Z') || created.created_at.includes('+') ? created.created_at : created.created_at + 'Z';
    expect(localDay(new Date(at))).toBe(yesterday);
    await expect(page.locator('#purchaseDate')).toHaveValue(localDay(new Date()));

    // R5 à l'écran : annulation (API) → « À récupérer auprès du fournisseur ».
    await apiPost(request, token, `/pwa/purchases/${created.id}/cancel`, { reason: 'Retour fournisseur' });
    await page.reload();
    await openMore(page, 'purchases');
    await expect(page.locator('#purchaseList')).toContainText('À récupérer auprès du fournisseur');
  });
});
