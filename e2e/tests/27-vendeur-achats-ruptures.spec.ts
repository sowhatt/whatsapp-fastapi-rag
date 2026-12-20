import { test, expect, login, openTab, uid, apiToken, apiPost, SELLER } from './helpers';

/** Écran Plus du vendeur, scanner, achats (fournisseur) et détail des ruptures. */

const auth = (t: string) => ({ Authorization: `Bearer ${t}` });

test.describe('Vendeur, achats et ruptures', () => {
  test('vendeur : le menu Plus ne montre que l’utile', async ({ page }) => {
    await login(page, SELLER);
    await openTab(page, 'more');
    for (const id of ['moreProducts', 'moreExpenses', 'moreCurrencies', 'moreSettings', 'morePurchases', 'moreSuppliers', 'moreFinancial']) {
      await expect(page.locator(`#${id}`), id).toBeHidden();
    }
    await expect(page.locator('#more [data-open-tab="customers"]')).toBeVisible();
    await expect(page.locator('#moreCalculator')).toBeVisible();
  });

  test('gérant : le menu Plus montre la gestion complète', async ({ page }) => {
    await login(page);
    await openTab(page, 'more');
    for (const id of ['moreProducts', 'moreCurrencies', 'moreSettings', 'morePurchases', 'moreSuppliers']) {
      await expect(page.locator(`#${id}`), id).toBeVisible();
    }
  });

  test('vendeur : le scanner existe à la caisse et à l’accueil', async ({ page }) => {
    await login(page, SELLER);
    await expect(page.locator('#quickScanner')).toBeVisible();
    await openTab(page, 'sales');
    await expect(page.locator('#expressScan')).toBeVisible();
  });

  test('API : le scan à l’achat retrouve le produit, 404 sinon, refusé au vendeur', async ({ request }) => {
    const owner = await apiToken(request);
    const seller = await apiToken(request, SELLER);
    const p = await apiPost(request, owner, '/pwa/products', {
      name: `Scan achat ${uid()}`, unit: 'carton', price: 2000, purchase_price: 1200, threshold: 0, stock: 3,
    });
    const gen = await request.post(`/pwa/products/${p.id}/internal-barcode`, { headers: auth(owner) });
    expect(gen.ok(), await gen.text()).toBeTruthy();
    const code = String((await gen.json()).barcode);

    const found = await request.get(`/pwa/purchases/barcode/${code}`, { headers: auth(owner) });
    expect(found.ok(), await found.text()).toBeTruthy();
    expect((await found.json()).product_id).toBe(p.id);

    expect((await request.get('/pwa/purchases/barcode/2999999999990', { headers: auth(owner) })).status()).toBe(404);
    expect((await request.get('/pwa/purchases/barcode/12', { headers: auth(owner) })).status()).toBe(422);
    expect((await request.get(`/pwa/purchases/barcode/${code}`, { headers: auth(seller) })).status()).toBe(403);
  });

  test('achat : bouton scanner et création de fournisseur proposés', async ({ page }) => {
    await login(page);
    await openTab(page, 'more');
    await page.locator('#morePurchases').click();
    await expect(page.locator('#purchaseScanBtn')).toBeVisible();
    await expect(page.locator('#purchaseSupplier option[value="__new__"]')).toHaveCount(1);
    await page.locator('#purchaseSupplier').selectOption('__new__');
    await expect(page.locator('#purchaseNewSupplier')).toBeVisible();
    await expect(page.locator('#purchaseSupplier')).toHaveValue('');
  });

  test('ruptures : détail, budget estimé et bouton Acheter', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Rupture ${uid()}`;
    await apiPost(request, owner, '/pwa/products', { name, unit: 'carton', price: 3000, purchase_price: 2000, threshold: 5, stock: 0 });
    await login(page);
    await page.locator('[data-open-tab="stockIntelligence"]').first().click();
    const card = page.locator('.stock-v2-product', { hasText: name });
    await expect(card).toBeVisible();
    await expect(card).toContainText('Rupture');
    await expect(card).toContainText('Seuil 5');
    await expect(card).toContainText('Coût d’achat');
    await expect(card.locator('[data-stock-buy]')).toBeVisible();
    await card.locator('[data-stock-buy]').click();
    await expect(page.locator('#purchases')).toBeVisible();
    await expect(page.locator('#purchaseProduct option:checked')).toContainText(name);
  });
});
