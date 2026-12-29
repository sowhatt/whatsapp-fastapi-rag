import { test, expect, login, openTab, openMore, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';

const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

test.describe('Vente au détail : sac, kilo et demi-kilo sur un seul stock', () => {
  test('le propriétaire relie le kilo au sac, puis vend 1 sac, 60 kg et 1 demi-kg', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Riz détail ${uid()}`;
    const sac = await apiPost(request, token, '/pwa/products', { name, unit: 'sac', price: 22000, purchase_price: 20000, threshold: 0, stock: 3 });

    await login(page);
    await openMore(page, 'products');
    await page.locator('#productSearch').fill(name);
    await page.locator(`[data-retail-product="${sac.id}"]`).click();
    const dialog = page.locator('.retail-dialog');
    await dialog.locator('[name=units]').fill('50');
    await dialog.locator('[name=price]').fill('500');
    await dialog.locator('[name=half]').check();
    await dialog.locator('[name=halfPrice]').fill('275');
    await expect(dialog.locator('.retail-preview')).toContainText('25');
    await page.screenshot(shot('1-vendre-au-detail'));
    await dialog.getByRole('button', { name: 'Enregistrer' }).click();
    await expect(page.locator('#toast')).toContainText('se vend maintenant aussi en kg');
    await expect(page.locator('#productList')).toContainText('150 kg (0 déjà ouverts + 3 sacs)');
    await page.locator('#productList').scrollIntoViewIfNeeded();
    await page.screenshot(shot('2-fiches-produits'));

    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(name);
    // Une seule carte pour le riz, avec ses trois unités dans l'ordre.
    const card = page.locator('#expressProductGrid .express-family');
    await expect(card).toHaveCount(1);
    await expect(card.locator('.express-unit-name b')).toHaveText(['sac', 'kg', 'demi-kg']);
    await expect(card.locator('.express-family-stock')).toHaveText('Stock : 3 sacs');
    const tile = (unit: string) => card.locator('.express-unit').filter({ has: page.locator('b', { hasText: new RegExp(`^${unit}$`) }) }).locator('[data-add-product]');
    await page.screenshot(shot('3-caisse'));

    // 3 sacs au panier : il ne reste plus un seul kilo à vendre.
    const sacTile = page.locator(`#expressProductGrid [data-add-product="${sac.id}"]`);
    await sacTile.click();
    await page.locator(`#expressProductGrid [data-cart-plus="${sac.id}"]`).click();
    await page.locator(`#expressProductGrid [data-cart-plus="${sac.id}"]`).click();
    await tile('kg').click();
    await expect(page.locator('#toast')).toContainText('Stock insuffisant');
    await page.locator(`#expressProductGrid [data-cart-minus="${sac.id}"]`).click();
    await page.locator(`#expressProductGrid [data-cart-minus="${sac.id}"]`).click();

    const kg = await findProduct(request, token, `${name} (kg)`);
    const demi = await findProduct(request, token, `${name} (demi-kg)`);
    await tile('kg').click();
    for (let i = 0; i < 2; i++) await page.locator(`#expressProductGrid [data-cart-plus="${kg.id}"]`).click();
    await tile('demi-kg').click();
    await page.locator('#expressCartBar').click();
    await expect(page.locator('#expressCart')).toContainText('reste 96 après cette vente'); // 100 - 3 - 1 ouvert
    await page.screenshot(shot('4-panier'));
    await page.locator('#expressValidateCart').click();
    await page.locator('#expressCheckout').click();
    await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
    await expect(page.locator('#toast')).toContainText('Vente express enregistrée');

    const stocks = async () => Promise.all([name, `${name} (kg)`, `${name} (demi-kg)`].map(async (n) => {
      const p = await findProduct(request, token, n);
      return [Number(p.stock), Number(p.sellable_stock)];
    }));
    expect(await stocks()).toEqual([[1, 1], [46, 96], [1, 193]]);

    // Pas de fausse alerte sur le kilo ; les sacs ouverts comptent dans la demande de sacs.
    const metrics = await apiGet(request, token, '/pwa/stock/intelligence?target_cover_days=30&safety_days=7');
    const rows = (metrics.items || metrics.products || metrics) as any[];
    const row = (id: number) => rows.find((m) => m.product_id === id);
    expect(row(kg.id).recommended_quantity).toBe(0);
    expect(row(kg.id).status).not.toBe('out_of_stock');
    expect(row(sac.id).velocity_30d).toBeGreaterThan(0);

    // Trop de kilos : refusé par le serveur, rien ne bouge.
    const refused = await request.post('/pwa/sales', { headers: { Authorization: `Bearer ${token}` },
      data: { items: [{ product_id: kg.id, quantity: 97 }], paid_amount: 48500, payment_channel: 'cash' } });
    expect(refused.status()).toBeGreaterThanOrEqual(400);
    expect(await stocks()).toEqual([[1, 1], [46, 96], [1, 193]]);
    await page.locator('#expressSearch').fill(name);
    await expect(card.locator('.express-family-stock')).toHaveText('Stock : 1 sac + 46,5 kg déjà ouverts');
    await page.screenshot(shot('11-stock-apres-vente'));
    expect(demi.detail_units).toBe(2);
  });

  test('corriger la contenance, ouvrir un sac, puis séparer sans rien perdre', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Maïs détail ${uid()}`;
    const sac = await apiPost(request, token, '/pwa/products', { name, unit: 'sac', price: 15000, purchase_price: 12000, threshold: 0, stock: 2 });
    const [kg] = await apiPost(request, token, `/pwa/products/${sac.id}/detail`, { unit: 'kg', units_per_parent: 50, price: 350 });
    await login(page);
    await openMore(page, 'products');
    await page.locator('#productSearch').fill(name);
    const open = () => page.locator(`[data-retail-product="${kg.id}"]`).click();
    await open();
    await page.locator('.retail-dialog [name=units]').fill('25');
    await page.getByRole('button', { name: 'Enregistrer la contenance' }).click();
    await expect(page.locator('#productList')).toContainText('1 sac = 25 kg');
    await open();
    await page.getByRole('button', { name: 'Ouvrir un sac maintenant' }).click();
    await expect(page.locator('#productList')).toContainText('50 kg (25 déjà ouverts + 1 sac)');
    await open();
    await page.getByRole('button', { name: 'Séparer du sac' }).click();
    await page.getByRole('button', { name: /^Confirmer/ }).click();
    await expect(page.locator('#productList')).not.toContainText('1 sac = 25 kg');
    expect(Number((await findProduct(request, token, `${name} (kg)`)).sellable_stock)).toBe(25);
  });
});
