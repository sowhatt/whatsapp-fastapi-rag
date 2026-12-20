import { test, expect, login, openTab, uid, apiToken, apiPost, findProduct } from './helpers';

test.describe('Vente hors ligne', () => {
  test('vente sans réseau : gardée sur le téléphone puis synchronisée au retour du réseau', async ({ page, context, request }) => {
    const token = await apiToken(request);
    const name = `Horsligne recette ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 800, purchase_price: 500, threshold: 0, stock: 10 });

    await login(page);
    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(name);
    await page.locator('#sales [data-add-product]', { hasText: name }).first().click();
    await page.locator('#sales [data-add-product]', { hasText: name }).first().click();

    // Coupure réseau au moment d'encaisser
    await context.setOffline(true);
    await page.locator('#expressCartBar').click();
    await page.locator('#expressValidateCart').click();
    await page.locator('#expressCheckout').click();
    await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
    await expect(page.locator('#toast')).toContainText('hors ligne');
    expect(Number((await findProduct(request, token, name)).stock), 'rien ne doit partir au serveur hors ligne').toBe(10);

    // Retour du réseau : la vente doit arriver une seule fois
    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await expect.poll(async () => Number((await findProduct(request, token, name)).stock), { timeout: 30_000 }).toBe(8);

    // Pas de doublon après un rechargement (nouvelle tentative de synchronisation)
    await page.reload();
    await page.waitForTimeout(3000);
    expect(Number((await findProduct(request, token, name)).stock)).toBe(8);
  });
});
