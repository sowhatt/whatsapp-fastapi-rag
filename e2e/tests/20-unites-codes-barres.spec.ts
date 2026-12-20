import { test, expect, login, openMore, openTab, uid, apiToken, apiPost, apiGet, findProduct, SELLER } from './helpers';

test.describe('Unité de vente : liste déroulante', () => {
  test('création de produit : unité choisie dans la liste', async ({ page, request }) => {
    const name = `Unité liste ${uid()}`;
    await login(page); await openMore(page, 'products');
    const picker = page.locator('.product-unit-field select.unit-picker');
    await expect(picker).toBeVisible();
    await expect(page.locator('#productUnit')).toBeHidden();
    await page.locator('#productName').fill(name);
    await page.locator('#productPrice').fill('1500');
    await page.locator('#productStock').fill('5');
    await picker.selectOption('sac');
    await page.locator('#productSubmitBtn').click();
    await expect(page.locator('#productList .product-stock-row', { hasText: name })).toBeVisible();
    expect((await findProduct(request, await apiToken(request), name)).unit).toBe('sac');
  });

  test('unité spécifique : « Autre unité… » ouvre la saisie', async ({ page, request }) => {
    const name = `Unité libre ${uid()}`;
    await login(page); await openMore(page, 'products');
    const picker = page.locator('.product-unit-field select.unit-picker');
    await page.locator('#productName').fill(name);
    await page.locator('#productPrice').fill('800');
    await picker.selectOption('__autre__');
    await expect(page.locator('#productUnit')).toBeVisible();
    await page.locator('#productUnit').fill('demi-sac');
    await page.locator('#productSubmitBtn').click();
    await expect(page.locator('#productList .product-stock-row', { hasText: name })).toBeVisible();
    expect((await findProduct(request, await apiToken(request), name)).unit).toBe('demi-sac');
    // L'unité spécifique apparaît ensuite dans la liste
    await page.reload(); await openMore(page, 'products');
    await page.locator('.product-unit-field select.unit-picker').focus();
    await expect(page.locator('.product-unit-field select.unit-picker').locator('option', { hasText: 'demi-sac' })).toHaveCount(1);
  });

  test('modifier un produit : son unité est présélectionnée', async ({ page, request }) => {
    const name = `Unité édition ${uid()}`;
    await apiPost(request, await apiToken(request), '/pwa/products', { name, unit: 'bidon', price: 900, purchase_price: 500, threshold: 0, stock: 2 });
    await login(page); await openMore(page, 'products');
    await page.locator('#productList .product-stock-row', { hasText: name }).locator('[data-edit-product]').click();
    await expect(page.locator('.product-unit-field select.unit-picker')).toHaveValue('bidon');
  });

  test('achat : unité du nouveau produit en liste déroulante', async ({ page }) => {
    await login(page); await openMore(page, 'purchases');
    await page.locator('#purchaseOpenProductsBtn').click();
    await page.locator('#purchaseProductSearch').fill(`Neuf ${uid()}`);
    await page.locator('#purchaseCreateProductBtn').click();
    await expect(page.locator('#purchaseNewProduct select.unit-picker')).toBeVisible();
  });
});

test.describe('Moteur de codes-barres internes', () => {
  test('générer les codes manquants, puis vendre à la douchette', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Code interne ${uid()}`;
    const p = await apiPost(request, token, '/pwa/products', { name, unit: 'pièce', price: 2500, purchase_price: 1500, threshold: 0, stock: 10 });
    await login(page); await openMore(page, 'products');
    await expect(page.locator('#barcodeEngineCard')).toBeVisible();
    await page.locator('#barcodeGenerateMissing').click();
    await expect(page.locator('#barcodeEngineStatus')).toContainText('créé');
    const codes = await apiGet(request, token, '/pwa/product-barcodes') as any[];
    const code = codes.find((c) => c.product_id === p.id)?.barcode;
    expect(code).toMatch(/^29\d{11}$/);
    // Second passage : rien à recréer
    const again = await apiPost(request, token, '/pwa/product-barcodes/generate', {});
    expect(again.created.some((c: any) => c.product_id === p.id)).toBe(false);
    // Douchette : le code tapé + Entrée dans la recherche de la caisse ajoute le produit
    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(code);
    await page.locator('#expressSearch').press('Enter');
    await expect(page.locator('#toast')).toContainText(name);
    await expect(page.locator('#expressCartBarUnits')).toContainText('1');
    // La recherche smart-catalog connaît aussi ce code
    const lookup = await apiGet(request, token, `/pwa/catalog/barcode/${code}`);
    expect(JSON.stringify(lookup)).toContain(name);
  });

  test('impression : planche d’étiquettes avec nom, prix et code', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Étiquette ${uid()}`;
    const p = await apiPost(request, token, '/pwa/products', { name, unit: 'pièce', price: 3000, purchase_price: 2000, threshold: 0, stock: 3 });
    await apiPost(request, token, '/pwa/product-barcodes/generate', { product_ids: [p.id] });
    await login(page); await openMore(page, 'products');
    await page.locator('#barcodePrintOpen').click();
    await page.locator('#barcodePrintSearch').fill(name);
    await page.locator(`[data-print-product="${p.id}"]`).check();
    await page.locator(`[data-print-qty="${p.id}"]`).fill('6');
    await expect(page.locator('#barcodePrintSummary')).toContainText('6 étiquette');
    const popupPromise = page.waitForEvent('popup');
    await page.locator('#barcodePrintGo').click();
    const popup = await popupPromise;
    await expect(popup.locator('.label')).toHaveCount(6);
    await expect(popup.locator('.label').first()).toContainText(name);
    await expect(popup.locator('.label svg').first()).toBeVisible();
    await expect(popup.locator('.price').first()).toContainText(/3[\s  ]?000/);
  });

  test('vendeur : pas d’accès au catalogue ; génération refusée par l’API', async ({ page, request }) => {
    await login(page, SELLER); await openTab(page, 'more');
    await expect(page.locator('#moreProducts')).toBeHidden();
    const seller = await apiToken(request, SELLER);
    const res = await request.post('/pwa/product-barcodes/generate', { headers: { Authorization: `Bearer ${seller}` } });
    expect(res.status()).toBe(403);
  });
});
