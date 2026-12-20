import { test, expect, login, openTab, uid, apiToken, apiPost } from './helpers';
import type { APIRequestContext } from '@playwright/test';

async function quickSale(request: APIRequestContext) {
  const token = await apiToken(request);
  const product = await apiPost(request, token, '/pwa/products', { name: `Affichage ${uid()}`, unit: 'unité', price: 1000, purchase_price: 500, threshold: 0, stock: 10 });
  return apiPost(request, token, '/pwa/sales', {
    occurred_at: new Date().toISOString(), customer_id: null, items: [{ product_id: product.id, quantity: 1 }],
    paid_amount: 1000, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(),
  });
}

test.describe('Affichage et cohérence', () => {
  test('l’heure d’une vente est affichée à l’heure locale du Bénin', async ({ page, request }) => {
    const sale = await quickSale(request);
    await login(page);
    await openTab(page, 'activity');
    const row = page.locator(`#activity [data-sale-actions="${sale.id}"]`);
    // Heure attendue : maintenant, en Africa/Porto-Novo (UTC+1)
    const expected = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Africa/Porto-Novo', hour: '2-digit', minute: '2-digit' })
      .format(new Date(sale.created_at.endsWith('Z') ? sale.created_at : sale.created_at + 'Z'));
    await expect(row, `ANOMALIE : heure UTC affichée comme heure locale (attendu ${expected})`).toContainText(expected);
  });

  test('le statut de la vente est affiché en français', async ({ page, request }) => {
    const sale = await quickSale(request);
    await login(page);
    await openTab(page, 'activity');
    const row = page.locator(`#activity [data-sale-actions="${sale.id}"]`);
    await expect(row).toBeVisible();
    await expect(row, 'ANOMALIE : statut technique « paid » affiché au commerçant').not.toContainText(/\b(paid|partial|unpaid|cancelled)\b/);
  });

  test('l’accueil n’affiche pas d’horodatage technique', async ({ page }) => {
    await login(page);
    await expect(page.locator('#commercialPeriodRead')).not.toBeEmpty();
    await expect(page.locator('#commercialPeriodRead'), 'ANOMALIE : horodatage ISO brut affiché').not.toContainText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/);
  });

  test('le reçu de vente n’affiche pas de données techniques', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Reçu ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 600, purchase_price: 300, threshold: 0, stock: 5 });
    await login(page);
    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(name);
    await page.locator('#sales [data-add-product]', { hasText: name }).first().click();
    await page.locator('#expressCartBar').click();
    await page.locator('#expressValidateCart').click();
    await page.locator('#expressCheckout').click();
    await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
    const receipt = page.locator('#commercialReceipt');
    await expect(receipt).toContainText('Vente remise');
    await expect(receipt, 'ANOMALIE : données techniques (horodatage ISO, JSON) dans le reçu').not.toContainText(/allocations|\{"|\d{4}-\d{2}-\d{2}T/);
  });

  test('le chiffre d’affaires de l’accueil augmente après une vente', async ({ page, request }) => {
    await login(page);
    const read = async () => Number((await page.locator('#statRevenue').innerText()).replace(/[^\d]/g, '')) || 0;
    await expect(page.locator('#statRevenue')).not.toHaveText('—');
    const before = await read();
    await quickSale(request);
    await page.reload();
    await expect(page.locator('#statRevenue')).not.toHaveText('—');
    await expect.poll(read).toBe(before + 1000);
  });
});
