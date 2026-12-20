import { test, expect, login, openMore, openTab, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Prépare une vente directement par l'API (comme la caisse) et renvoie le reçu. */
async function apiSale(request: APIRequestContext, token: string, productId: number, qty: number, paid: number,
  extra: Record<string, unknown> = {}) {
  return apiPost(request, token, '/pwa/sales', {
    occurred_at: new Date().toISOString(),
    customer_id: null,
    items: [{ product_id: productId, quantity: qty }],
    paid_amount: paid,
    payment_channel: 'cash',
    due_date: null,
    offline_sale_id: crypto.randomUUID(),
    ...extra,
  });
}

test.describe('Annulation de vente', () => {
  test('le propriétaire annule une vente avec motif : stock réintégré', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Annul recette ${uid()}`;
    const product = await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 1000, purchase_price: 600, threshold: 1, stock: 10 });
    const sale = await apiSale(request, token, product.id, 4, 4000);
    expect(Number((await findProduct(request, token, name)).stock)).toBe(6);

    await login(page);
    await openTab(page, 'activity');
    await page.locator(`#activity [data-sale-actions="${sale.id}"]`).click();
    await expect(page.locator('#saleActionSheet')).toBeVisible();

    // Boîte d'annulation intégrée (P8) : plus de dialogue natif.
    await page.locator('#saleCancelBtn').click();
    const box = page.locator('dialog.sale-cancel-dialog');
    await box.locator('#saleCancelReason').fill('Erreur de saisie (recette)');
    await box.getByRole('button', { name: 'Confirmer l’annulation' }).click();
    await expect(page.locator('#toast')).toContainText('Vente annulée');
    await expect.poll(async () => Number((await findProduct(request, token, name)).stock)).toBe(10);
  });

  test('annulation sans motif : refusée, stock inchangé', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Annul2 recette ${uid()}`;
    const product = await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 1000, purchase_price: 600, threshold: 1, stock: 5 });
    const sale = await apiSale(request, token, product.id, 1, 1000);

    await login(page);
    await openTab(page, 'activity');
    await page.locator(`#activity [data-sale-actions="${sale.id}"]`).click();
    await page.locator('#saleCancelBtn').click();
    const box = page.locator('dialog.sale-cancel-dialog');
    await box.getByRole('button', { name: 'Confirmer l’annulation' }).click();
    await expect(box.getByRole('alert')).toContainText('motif');
    await box.getByRole('button', { name: 'Ne pas annuler' }).click();
    await expect(box).toHaveCount(0);
    expect(Number((await findProduct(request, token, name)).stock)).toBe(4);
  });
});

test.describe('Encaissement de créance client', () => {
  test('un client règle une partie de sa dette', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Créance recette ${uid()}`;
    const client = `Débiteur ${uid()}`;
    const product = await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 20000, purchase_price: 15000, threshold: 1, stock: 5 });
    const customer = await apiPost(request, token, '/pwa/customers', { name: client, phone: '22966000000' });
    const due = new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10);
    await apiSale(request, token, product.id, 1, 0, { customer_id: customer.id, due_date: due });
    expect(Number((await apiGet(request, token, `/pwa/customers/${customer.id}/debt`)).debt)).toBe(20000);

    await login(page);
    await openMore(page, 'customers');
    const pay = page.locator('#receivableList [data-receivable-pay]', { has: page.locator(`text=${client}`) })
      .or(page.locator('#receivableList article, #receivableList .item', { hasText: client }).locator('[data-receivable-pay]'))
      .first();
    await pay.click();
    await expect(page.locator('#receivablePaymentSheet')).toBeVisible();
    await page.locator('#receivablePaymentAmount').fill('5000');
    await page.locator('#receivablePaymentSubmitBtn').click();
    const dialog = page.locator('dialog.commercial-confirm');
    if (await dialog.waitFor({ timeout: 3000 }).then(() => true, () => false)) {
      await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
    }
    await expect.poll(async () => Number((await apiGet(request, token, `/pwa/customers/${customer.id}/debt`)).debt), { timeout: 15_000 }).toBe(15000);
  });
});
