import { test, expect, login, openMore, uid, apiToken, findProduct } from './helpers';

test.describe('Catalogue produits', () => {
  test.beforeEach(async ({ page }) => { await login(page); await openMore(page, 'products'); });

  test('créer un produit : il apparaît dans la liste avec prix et stock', async ({ page, request }) => {
    const name = `Riz recette ${uid()}`;
    await page.locator('#productName').fill(name);
    await page.locator('#productPrice').fill('2500');
    await page.locator('#productPurchasePrice').fill('2000');
    await page.locator('#productStock').fill('20');
    await page.locator('#productThreshold').fill('5');
    await page.locator('#productSubmitBtn').click();

    const row = page.locator('#productList .product-stock-row', { hasText: name });
    await expect(row).toBeVisible();
    await expect(row).toContainText('Stock boutique: 20');
    await expect(row).toContainText(/2[\s  .]?500/);

    // Vérification côté serveur
    const p = await findProduct(request, await apiToken(request), name);
    expect(p, 'produit enregistré en base').toBeTruthy();
    expect(Number(p.price)).toBe(2500);
    expect(Number(p.stock)).toBe(20);
  });

  test('doublon de nom refusé', async ({ page }) => {
    const name = `Huile recette ${uid()}`;
    for (let i = 0; i < 2; i++) {
      await page.locator('#productName').fill(name);
      await page.locator('#productPrice').fill('1000');
      await page.locator('#productStock').fill('3');
      await page.locator('#productSubmitBtn').click();
      if (i === 0) await expect(page.locator('#productList .product-stock-row', { hasText: name })).toBeVisible();
    }
    await expect(page.locator('#toast')).toContainText('déjà présent');
    await expect(page.locator('#productList .product-stock-row', { hasText: name })).toHaveCount(1);
  });

  test('nom obligatoire : le formulaire ne part pas', async ({ page, request }) => {
    const before = (await (await request.get('/pwa/products', { headers: { Authorization: `Bearer ${await apiToken(request)}` } })).json()).length;
    await page.locator('#productName').fill('');
    await page.locator('#productPrice').fill('1000');
    await page.locator('#productSubmitBtn').click();
    expect(await page.locator('#productName').evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
    const after = (await (await request.get('/pwa/products', { headers: { Authorization: `Bearer ${await apiToken(request)}` } })).json()).length;
    expect(after).toBe(before);
  });

  test('prix négatif refusé', async ({ page }) => {
    await page.locator('#productName').fill(`Négatif ${uid()}`);
    await page.locator('#productPrice').fill('-100');
    await page.locator('#productSubmitBtn').click();
    expect(await page.locator('#productPrice').evaluate((el: HTMLInputElement) => el.validity.valid)).toBe(false);
  });

  test('modifier le prix d’un produit', async ({ page, request }) => {
    const name = `Sucre recette ${uid()}`;
    await page.locator('#productName').fill(name);
    await page.locator('#productPrice').fill('800');
    await page.locator('#productStock').fill('10');
    await page.locator('#productSubmitBtn').click();
    const row = page.locator('#productList .product-stock-row', { hasText: name });
    await row.locator('[data-edit-product]').click();
    await expect(page.locator('#productName')).toHaveValue(name);
    await page.locator('#productPrice').fill('900');
    await page.locator('#productSubmitBtn').click();
    await expect(row).toContainText('900');
    const p = await findProduct(request, await apiToken(request), name);
    expect(Number(p.price)).toBe(900);
  });

  test('réapprovisionner augmente le stock', async ({ page, request }) => {
    const name = `Savon recette ${uid()}`;
    await page.locator('#productName').fill(name);
    await page.locator('#productPrice').fill('300');
    await page.locator('#productStock').fill('4');
    await page.locator('#productSubmitBtn').click();
    const row = page.locator('#productList .product-stock-row', { hasText: name });
    await row.locator('[data-restock-product]').click();
    await expect(page.locator('#productRestockCard')).toBeVisible();
    await page.locator('#productRestockQuantity').fill('6');
    await page.locator('#productRestockPurchasePrice').fill('200');
    await page.locator('#productRestockSubmitBtn').click();
    await expect(row).toContainText('Stock boutique: 10');
    const p = await findProduct(request, await apiToken(request), name);
    expect(Number(p.stock)).toBe(10);
  });
});
