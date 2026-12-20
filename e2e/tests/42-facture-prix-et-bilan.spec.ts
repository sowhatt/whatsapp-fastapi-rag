import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet } from './helpers';

/** Jo, 4 déc. : (1) facture scannée dont un prix d'achat n'est pas lu → on ne reste pas bloqué ;
 *  (2) le clic sur la notification de 19h ouvre le bilan complet. */

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

test('facture : prix d’achat non lu saisi sur la ligne, prix de vente saisis chiffre par chiffre, achat enregistré', async ({ page, request }) => {
  const owner = await apiToken(request);
  const a = `Fact A ${uid()}`, b = `Fact B ${uid()}`;
  await page.route('**/pwa/catalog/analyze', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ source: 'invoice', requires_confirmation: true, matches: { '0': [], '1': [] },
      candidates: [
        { name: a, quantity: 3, purchase_price: 1000, currency: 'XOF', unit: 'unité' },
        { name: b, quantity: 2, purchase_price: null, currency: 'XOF', unit: 'unité' },
      ] }),
  }));
  await login(page);
  await openMore(page, 'purchases');
  await page.locator('#purchaseScanBtn').click();
  await page.locator('#catalogModes [data-catalog-source="invoice"]').click();
  await page.locator('#catalogGalleryInput').setInputFiles({ name: 'f.png', mimeType: 'image/png', buffer: PNG });
  await page.locator('#catalogAnalyzeBtn').click();
  await page.locator('#catalogPrepareBtn').click();

  const lineB = page.locator('#purchaseCart .purchase-line', { hasText: b });
  const lineA = page.locator('#purchaseCart .purchase-line', { hasText: a });
  // La ligne sans prix d'achat propose un champ pour le saisir, et le bouton y mène
  await expect(lineB.locator('[data-purchase-unit-cost]')).toBeVisible();
  await expect(page.locator('#purchaseSubmitHint')).toContainText('prix d’achat');
  await page.locator('[data-purchase-goto]').click();
  await expect(lineB.locator('[data-purchase-unit-cost]')).toBeFocused();
  await page.keyboard.type('600');
  await expect(lineB.locator('[data-purchase-unit-cost]')).toBeFocused();   // pas de perte de focus
  await expect(page.locator('#purchaseTotal')).toContainText('4'); // 3×1000 + 2×600 = 4 200

  // Prix de vente : champs vides, saisie clavier chiffre par chiffre
  for (const [line, price] of [[lineA, '1400'], [lineB, '900']] as const) {
    const field = line.locator('[data-purchase-sale-price]');
    await expect(field).toHaveValue('');
    await field.click();
    for (const ch of price) { await page.keyboard.type(ch); await expect(field).toBeFocused(); }
    await expect(field).toHaveValue(price);
  }
  await page.locator('#purchasePaymentMode').selectOption('paid');
  await expect(page.locator('#purchaseSubmitBtn')).toBeEnabled();
  await page.locator('#purchaseSubmitBtn').click();
  await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
  await expect(page.locator('#purchaseValidationMessage')).toContainText(/enregistré/i);

  const list = await apiGet(request, owner, '/pwa/products');
  expect(list.find((p: any) => p.name === a)?.price).toBe(1400);
  expect(list.find((p: any) => p.name === b)?.price).toBe(900);
  expect(list.find((p: any) => p.name === b)?.purchase_price).toBe(600);
});

test('bilan du jour : /pwa/push/digest renvoie le détail et la fenêtre s’ouvre au clic de la notification', async ({ page, request }) => {
  const owner = await apiToken(request);
  const data = await apiGet(request, owner, '/pwa/push/digest');
  expect(data.title).toContain('Bilan du jour');
  expect(data.lines.map((l: any) => l.label)).toEqual(
    ["Chiffre d'affaires", 'Nombre de ventes', 'Dépenses', 'Stock en mouvement', 'Ruptures']);

  await login(page);
  // le service worker envoie ce même appel au clic sur la notification
  await page.evaluate(() => (window as any).whatzabiShowDigest());
  await expect(page.locator('#digestModal')).toContainText('Chiffre d\'affaires', { timeout: 15000 });
  await expect(page.locator('#digestModal')).toContainText('Ruptures');
  await page.locator('[data-digest-close]').click();
  await expect(page.locator('#digestModal')).toHaveCount(0);
});
