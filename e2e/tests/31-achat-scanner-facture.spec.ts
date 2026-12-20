import { test, expect, login, openMore, uid, apiToken, apiPost } from './helpers';

/** Achat : le scanner propose photo produit / facture / code-barres, comme le catalogue. */

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

test('achat : le scanner propose les 3 entrées et une facture remplit le panier', async ({ page, request }) => {
  const owner = await apiToken(request);
  const known = `Facture connu ${uid()}`;
  const fresh = `Facture nouveau ${uid()}`;
  const p = await apiPost(request, owner, '/pwa/products', { name: known, unit: 'unité', price: 1500, purchase_price: 800, threshold: 0, stock: 1 });

  await page.route('**/pwa/catalog/analyze', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      source: 'invoice', requires_confirmation: true,
      candidates: [
        { name: known, quantity: 4, purchase_price: 900, currency: 'XOF', unit: 'unité' },
        { name: fresh, quantity: 2, purchase_price: 500, currency: 'XOF', unit: 'unité' },
      ],
      matches: { '0': [{ product_id: p.id, name: known, score: 1 }], '1': [] },
    }),
  }));

  await login(page);
  await openMore(page, 'purchases');
  await page.locator('#purchaseScanBtn').click();

  // Les trois entrées du catalogue sont proposées
  await expect(page.locator('#catalogModes [data-catalog-source="product"]')).toBeVisible();
  await expect(page.locator('#catalogModes [data-catalog-source="invoice"]')).toBeVisible();
  await expect(page.locator('#catalogModes [data-catalog-source="barcode"]')).toBeVisible();

  await page.locator('#catalogModes [data-catalog-source="invoice"]').click();
  await page.locator('#catalogGalleryInput').setInputFiles({ name: 'facture.png', mimeType: 'image/png', buffer: PNG });
  await page.locator('#catalogAnalyzeBtn').click();
  await expect(page.locator('#catalogPrepareBtn')).toContainText('Ajouter à l’achat');
  await page.locator('#catalogPrepareBtn').click();

  // Le panier contient les deux lignes ; le produit inconnu est créé à stock 0
  const cart = page.locator('#purchaseCart');
  await expect(cart).toContainText(known);
  await expect(cart).toContainText(fresh);
  await expect(page.locator('#purchaseScanStatus')).toContainText('2 lignes ajoutées');
  await expect(page.locator('#purchaseScanStatus')).toContainText('1 nouveau produit');
  // Aucune fiche de catalogue n'a été créée avec le stock de la facture
  const list = await (await request.get('/pwa/products', { headers: { Authorization: `Bearer ${owner}` } })).json();
  expect(list.find((x: any) => x.name === fresh)?.stock).toBe(0);
});

test('achat : photo produit reconnue → produit sélectionné ; inconnue → fiche pré-remplie', async ({ page, request }) => {
  const owner = await apiToken(request);
  const known = `Photo connu ${uid()}`;
  const fresh = `Photo nouveau ${uid()}`;
  const p = await apiPost(request, owner, '/pwa/products', { name: known, unit: 'unité', price: 1500, purchase_price: 800, threshold: 0, stock: 1 });
  let answer = { name: known, match: true };
  await page.route('**/pwa/catalog/analyze', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      source: 'product', requires_confirmation: true,
      candidates: [{ name: answer.name, brand: null, packaging: null, unit: 'unité' }],
      matches: { '0': answer.match ? [{ product_id: p.id, name: known, score: 1 }] : [] },
    }),
  }));

  await login(page);
  await openMore(page, 'purchases');

  const scan = async () => {
    await page.locator('#purchaseScanBtn').click();
    await page.locator('#catalogModes [data-catalog-source="product"]').click();
    await page.locator('#catalogGalleryInput').setInputFiles({ name: 'p.png', mimeType: 'image/png', buffer: PNG });
    await page.locator('#catalogAnalyzeBtn').click();
    await expect(page.locator('#catalogPrepareBtn')).toContainText('Ajouter à l’achat');
    await page.locator('#catalogPrepareBtn').click();
  };

  await scan();
  await expect(page.locator('#purchaseScanStatus')).toContainText(known);

  answer = { name: fresh, match: false };
  await scan();
  await expect(page.locator('#purchaseNewProduct')).toBeVisible();
  await expect(page.locator('#purchaseNewProductName')).toHaveValue(fresh);
});
