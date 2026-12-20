import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet } from './helpers';

/**
 * Réception séparée : on achète 100 packs d'eau, on en approvisionne 50 d'abord
 * avec son propre prix de vente, puis le reste. Rien n'entre en stock avant la réception.
 */
async function product(request: any, owner: string, name: string) {
  const created = await apiPost(request, owner, '/pwa/products', { name, unit: 'pack', price: 0, purchase_price: 0, threshold: 0, stock: 0 });
  return created.id as number;
}
const stockOf = async (request: any, owner: string, id: number) =>
  (await apiGet(request, owner, '/pwa/products')).find((p: any) => p.id === id);

test.describe('Achat puis approvisionnement séparé', () => {
  test('100 packs achetés, 50 approvisionnés avec prix de vente, puis le reste', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Eau ${uid()}`;
    const id = await product(request, owner, name);
    await apiPost(request, owner, '/pwa/purchases', {
      idempotency_key: 'reception-sep-' + uid(), items: [{ product_id: id, quantity: 100, unit_cost: 1000 }],
      paid_amount: 100000, payment_channel: 'cash', reception: 'separate',
    });
    expect((await stockOf(request, owner, id)).stock, 'ANOMALIE : du stock est entré avant la réception').toBe(0);

    await login(page);
    await openMore(page, 'purchases');
    const group = page.locator(`[data-receive-product="${id}"]`);
    await expect(group).toContainText('100');
    await expect(page.locator('#toReceiveBadge')).not.toBeEmpty();

    // Prix de vente obligatoire pour un produit sans prix.
    await group.locator('[data-receive-qty]').fill('50');
    await group.locator('[data-receive-product-btn]').click();
    await expect(page.locator('#toReceiveMessage')).toContainText(/prix de vente/i);
    expect((await stockOf(request, owner, id)).stock).toBe(0);

    await group.locator('[data-receive-price]').fill('1400');
    await group.locator('[data-receive-product-btn]').click();
    await expect(page.locator(`[data-receive-product="${id}"]`)).toContainText('50 pack', { timeout: 10000 });
    const half = await stockOf(request, owner, id);
    expect(half.stock).toBe(50);
    expect(half.price).toBe(1400);

    // « Tout approvisionner » solde le reste.
    await page.locator('#receiveAllBtn').click();
    await expect.poll(async () => (await stockOf(request, owner, id)).stock, { timeout: 10000 }).toBe(100);
    await expect(page.locator('#toReceiveCard')).toBeHidden();
  });

  test('l’achat via l’écran avec « reçois plus tard » n’entre pas en stock', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Later ${uid()}`;
    const id = await product(request, owner, name);
    await login(page);
    await openMore(page, 'purchases');
    await page.locator('#purchaseLater').check();
    await page.locator('#purchaseOpenProductsBtn').click();
    await page.locator('#purchaseProduct').selectOption(String(id));
    await page.locator('#purchaseQty').fill('10');
    await page.locator('#purchaseUnitCost').fill('500');
    await page.locator('#purchaseAddLineBtn').click();
    await expect(page.locator('#purchaseCart')).toContainText('approvisionnement');
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await expect(page.locator('#purchaseSubmitBtn')).toBeEnabled();
    await page.locator('#purchaseSubmitBtn').click();
    await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
    await expect(page.locator('#purchaseValidationMessage')).toContainText(/enregistré/i);
    expect((await stockOf(request, owner, id)).stock).toBe(0);
    await expect(page.locator(`[data-receive-product="${id}"]`)).toContainText('10');
    await expect(page.locator('#purchaseList')).toContainText('10 à approvisionner');
  });

  test('non livré : la marchandise manquante sort de la liste sans entrer en stock', async ({ page, request }) => {
    const owner = await apiToken(request);
    const id = await product(request, owner, `NL ${uid()}`);
    await apiPost(request, owner, '/pwa/purchases', {
      idempotency_key: 'reception-nl-' + uid(), items: [{ product_id: id, quantity: 20, unit_cost: 100 }],
      paid_amount: 2000, payment_channel: 'cash', reception: 'separate',
    });
    await login(page);
    await openMore(page, 'purchases');
    const group = page.locator(`[data-receive-product="${id}"]`);
    await group.locator('[data-receive-undelivered]').click();
    await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
    await expect(page.locator(`[data-receive-product="${id}"]`)).toHaveCount(0, { timeout: 10000 });
    expect((await stockOf(request, owner, id)).stock).toBe(0);
  });
});
