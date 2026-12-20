import { test, expect, login, openTab, openMore, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';

/** Jo, 8 déc. : la catégorie se renseigne à l'entrée du produit (fiche, scan de facture)
 *  et sert d'onglets à la vente express. */

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

test('vente express : onglets de catégories filtrent la grille, « Tout » revient à la vue normale', async ({ page, request }) => {
  const owner = await apiToken(request);
  const s = uid();
  const femme = await apiPost(request, owner, '/pwa/categories', { name: `Femme ${s}` });
  const homme = await apiPost(request, owner, '/pwa/categories', { name: `Homme ${s}` });
  const robe = `Robe ${s}`, chemise = `Chemise ${s}`, divers = `Divers ${s}`;
  for (const [name, category_id] of [[robe, femme.id], [chemise, homme.id], [divers, null]] as const) {
    await apiPost(request, owner, '/pwa/products', { name, unit: 'pièce', price: 5000, purchase_price: 3000, threshold: 1, stock: 5, category_id });
  }
  await login(page);
  await openTab(page, 'sales');

  const tabs = page.locator('#expressCategoryTabs');
  await expect(tabs).toBeVisible();
  await expect(tabs.locator('[data-express-cat="all"]')).toHaveAttribute('aria-selected', 'true');
  await tabs.locator(`[data-express-cat="${femme.id}"]`).click();
  await expect(page.locator('#expressProductGrid [data-add-product]', { hasText: robe })).toBeVisible();
  await expect(page.locator('#expressProductGrid [data-add-product]', { hasText: chemise })).toHaveCount(0);
  await expect(page.locator('#expressFrequentSection')).toBeHidden();

  // Un produit de la catégorie s'ajoute au panier comme d'habitude
  await page.locator('#expressProductGrid [data-add-product]', { hasText: robe }).click();
  await expect(page.locator('#expressCartBarCount')).toContainText('1');

  await tabs.locator('[data-express-cat="none"]').click();
  await expect(page.locator('#expressProductGrid [data-add-product]', { hasText: divers })).toBeVisible();

  // La recherche reste globale et repasse sur « Tout »
  await page.locator('#expressSearch').fill(chemise);
  await expect(tabs.locator('[data-express-cat="all"]')).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#expressSuggestions')).toContainText(chemise);
});

test('fiche produit : une catégorie tapée est créée et rattachée au produit', async ({ page, request }) => {
  const owner = await apiToken(request);
  const name = `Bonnet ${uid()}`, cat = `Accessoires ${uid()}`;
  await login(page);
  await openMore(page, 'products');
  await page.locator('#productName').fill(name);
  await page.locator('#productCategory').fill(cat);
  await page.locator('#productPrice').fill('2000');
  await page.locator('#productPurchasePrice').fill('1200');
  await page.locator('#productStock').fill('4');
  await page.locator('#productSubmitBtn').click();
  await expect(page.locator('#productList .product-stock-row', { hasText: name })).toBeVisible();

  const categories = await apiGet(request, owner, '/pwa/categories');
  const created = categories.find((c: any) => c.name === cat);
  expect(created, 'catégorie créée').toBeTruthy();
  expect((await findProduct(request, owner, name)).category_id).toBe(created.id);

  // Modification : la catégorie est préremplie
  await page.locator('#productList .product-stock-row', { hasText: name }).getByRole('button', { name: /modifier/i }).first().click();
  await expect(page.locator('#productCategory')).toHaveValue(cat);
});

test('facture scannée : la catégorie de la ligne est enregistrée sur le nouveau produit', async ({ page, request }) => {
  const owner = await apiToken(request);
  const s = uid();
  const a = `Facture Robe ${s}`, cat = `Femme ${s}`;
  await page.route('**/pwa/catalog/analyze', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ source: 'invoice', requires_confirmation: true, matches: { '0': [] },
      candidates: [{ name: a, quantity: 2, purchase_price: 3000, currency: 'XOF', unit: 'pièce' }] }),
  }));
  await login(page);
  await openMore(page, 'purchases');
  await page.locator('#purchaseScanBtn').click();
  await page.locator('#catalogModes [data-catalog-source="invoice"]').click();
  await page.locator('#catalogGalleryInput').setInputFiles({ name: 'f.png', mimeType: 'image/png', buffer: PNG });
  await page.locator('#catalogAnalyzeBtn').click();
  const field = page.locator('#catalogCandidateList .invoice-line-category').first();
  await expect(field).toBeVisible();
  await expect(field).toHaveAttribute('aria-label', 'Catégorie');
  await field.fill(cat);
  await page.locator('#catalogPrepareBtn').click();
  await expect(page.locator('#purchaseCart .purchase-line', { hasText: a })).toBeVisible();

  const product = await findProduct(request, owner, a);
  const categories = await apiGet(request, owner, '/pwa/categories');
  expect(product.category_id).toBe(categories.find((c: any) => c.name === cat)?.id);
});

test('suggestion : un produit au nom proche d’un produit classé reçoit sa catégorie', async ({ page, request }) => {
  const owner = await apiToken(request);
  const s = uid();
  const cat = await apiPost(request, owner, '/pwa/categories', { name: `Chaussures ${s}` });
  await apiPost(request, owner, '/pwa/products', { name: `Sandale cuir ${s}`, unit: 'paire', price: 9000, purchase_price: 5000, threshold: 1, stock: 3, category_id: cat.id });
  await login(page);
  await openMore(page, 'products');
  await page.locator('#productName').fill(`Sandale toile ${s}`);
  const suggested = await page.evaluate((n) => (window as any).whatzabiCategories.suggest(n), `Sandale toile ${s}`);
  expect(suggested).toBe(`Chaussures ${s}`);
});

test('onglets : la bande garde sa position quand on touche un onglet éloigné', async ({ page, request }) => {
  const owner = await apiToken(request);
  const s = uid();
  const ids: number[] = [];
  for (const n of ['Alimentation', 'Boissons', 'Cosmétiques', 'Électronique', 'Ménage', 'Vêtements femme', 'Vêtements homme']) {
    const c = await apiPost(request, owner, '/pwa/categories', { name: `${n} ${s}` });
    ids.push(c.id);
    await apiPost(request, owner, '/pwa/products', { name: `${n} article ${s}`, unit: 'pièce', price: 1000, purchase_price: 500, threshold: 1, stock: 3, category_id: c.id });
  }
  await login(page);
  await openTab(page, 'sales');
  const last = page.locator(`#expressCategoryTabs [data-express-cat="${ids[ids.length - 1]}"]`);
  await last.scrollIntoViewIfNeeded();
  await last.click();
  const left = await page.locator('#expressCategoryTabs').evaluate((el) => el.scrollLeft);
  expect(left).toBeGreaterThan(0);
  await expect(page.locator('#expressProductGrid [data-add-product]').first()).toContainText('Vêtements homme');
});
