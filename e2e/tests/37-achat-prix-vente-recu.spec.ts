import { test, expect, login, openMore, openTab, uid, apiToken, apiPost, apiGet } from './helpers';

/**
 * Achat par scan de facture : prix de vente proposé + reçu d'achat lisible / PDF.
 * Défauts constatés par Jo :
 *  1. les produits créés par le scan arrivent au catalogue SANS prix de vente ;
 *  2. l'achat ne propose pas de prix de vente ;
 *  3. « Consulter le reçu » n'affiche que des totaux (pas de lignes), sans PDF.
 */

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

async function scanInvoice(page: any, candidates: any[], matches: Record<string, any[]>) {
  await page.route('**/pwa/catalog/analyze', (route: any) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ source: 'invoice', requires_confirmation: true, candidates, matches }),
  }));
  await login(page);
  await openMore(page, 'purchases');
  await page.locator('#purchaseScanBtn').click();
  await page.locator('#catalogModes [data-catalog-source="invoice"]').click();
  await page.locator('#catalogGalleryInput').setInputFiles({ name: 'facture.png', mimeType: 'image/png', buffer: PNG });
  await page.locator('#catalogAnalyzeBtn').click();
  await page.locator('#catalogPrepareBtn').click();
}

test.describe('Achat : prix de vente et reçu', () => {
  test('le scan de facture propose un prix de vente pour chaque ligne et le catalogue le reçoit', async ({ page, request }) => {
    const owner = await apiToken(request);
    const fresh = `Scan nouveau ${uid()}`;
    await scanInvoice(page, [{ name: fresh, quantity: 3, purchase_price: 1000, currency: 'XOF', unit: 'unité' }], { '0': [] });

    const line = page.locator('#purchaseCart .purchase-line', { hasText: fresh });
    await expect(line).toBeVisible();

    // Le commerçant garde la main : champ vide pour un produit neuf, suggestion facultative.
    const sale = line.locator('[data-purchase-sale-price]');
    await expect(sale, 'ANOMALIE : aucun champ prix de vente dans la ligne d’achat').toBeVisible();
    expect(Number(await sale.inputValue()), 'Aucun prix ne doit être imposé à un produit neuf').toBe(0);
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();
    await expect(page.locator('#purchaseSubmitHint')).toContainText('prix de vente');
    await expect(line.locator('[data-purchase-suggest]')).toContainText('1');

    // L'utilisateur le valide : le produit du catalogue reçoit ce prix à l'enregistrement.
    await sale.fill('1400');
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await page.locator('#purchaseSubmitBtn').click();
    await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
    await expect(page.locator('#purchaseValidationMessage')).toContainText(/enregistré/i);

    const list = await apiGet(request, owner, '/pwa/products');
    const created = list.find((p: any) => p.name === fresh);
    expect(created?.price, 'ANOMALIE : le produit est au catalogue sans prix de vente').toBe(1400);
    expect(created?.stock).toBe(3);
  });

  test('prix du catalogue modifiable à la baisse ou à la hausse selon le marché', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Marche ${uid()}`;
    await apiPost(request, owner, '/pwa/products', { name, unit: 'unité', price: 3000, purchase_price: 1000, threshold: 0, stock: 1 });
    await scanInvoice(page, [{ name, quantity: 2, purchase_price: 1100, currency: 'XOF', unit: 'unité' }],
      { '0': [{ product_id: (await apiGet(request, owner, '/pwa/products')).find((p: any) => p.name === name).id, name, score: 1 }] });

    const line = page.locator('#purchaseCart .purchase-line', { hasText: name });
    const sale = line.locator('[data-purchase-sale-price]');
    await expect(sale).toHaveValue('3000');            // prix actuel du catalogue conservé par défaut
    await sale.fill('2500');                           // le marché a baissé
    await expect(line).toContainText(/baisse de 17 %/);
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await page.locator('#purchaseSubmitBtn').click();
    await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
    await expect(page.locator('#purchaseValidationMessage')).toContainText(/enregistré/i);
    const list = await apiGet(request, owner, '/pwa/products');
    expect(list.find((p: any) => p.name === name)?.price).toBe(2500);
  });

  test('« Consulter le reçu » liste les lignes et propose un PDF professionnel', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Recu ligne ${uid()}`;
    const p = await apiPost(request, owner, '/pwa/products', { name, unit: 'carton', price: 3000, purchase_price: 1000, threshold: 0, stock: 0 });
    const purchase = await apiPost(request, owner, '/pwa/purchases', {
      idempotency_key: 'recu-' + uid(), items: [{ product_id: p.id, quantity: 4, unit_cost: 1200 }],
      paid_amount: 4800, payment_channel: 'cash',
    });

    await login(page);
    await openMore(page, 'purchases');
    await page.locator(`[data-purchase-receipt="${purchase.id}"]`).click();

    const receipt = page.locator('#purchaseReceiptBox');
    await expect(receipt).toBeVisible();
    // DÉFAUT 3 : lignes, quantités, prix unitaires et totaux lisibles.
    await expect(receipt, 'ANOMALIE : le reçu ne détaille pas les produits achetés').toContainText(name);
    await expect(receipt).toContainText(/4\s*(×|x)/);
    await expect(receipt.locator('table, .receipt-lines')).toBeVisible();
    await expect(receipt).not.toContainText(/allocations|\{"|\d{4}-\d{2}-\d{2}T/);

    // PDF : le reçu A4 s'ouvre DANS l'application et peut toujours être fermé.
    const pdfButton = receipt.getByRole('button', { name: /pdf/i });
    await expect(pdfButton, 'ANOMALIE : aucun bouton PDF sur le reçu d’achat').toBeVisible();
    await pdfButton.click();
    const overlay = page.locator('#purchaseReceiptOverlay');
    await expect(overlay).toBeVisible();
    const doc = page.frameLocator('#purchaseReceiptOverlay iframe').locator('body');
    await expect(doc).toContainText(name);
    await expect(doc).toContainText(/Reçu d.achat/i);
    await expect(doc).toContainText(/4\s*800/);
    await expect(overlay.getByRole('button', { name: /imprimer/i })).toBeVisible();
    // ANOMALIE signalée par Jo : impossible de revenir en arrière depuis le PDF.
    await overlay.getByRole('button', { name: /fermer/i }).click();
    await expect(overlay).toHaveCount(0);
    await expect(page.locator('#purchaseReceiptBox')).toBeVisible();
    // Le reçu ne reste pas collé en haut des autres écrans, et se ferme.
    await page.locator('#purchaseReceiptBox').getByRole('button', { name: /fermer le reçu/i }).click();
    await expect(page.locator('#purchaseReceiptBox')).toHaveCount(0);
    await openTab(page, 'dashboard');
    await expect(page.locator('#purchaseReceiptBox')).toHaveCount(0);
  });
});
