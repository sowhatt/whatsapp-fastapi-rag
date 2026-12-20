import { test, expect, login, openMore, uid, apiToken, apiPost } from './helpers';

test.describe('Achat : repères visuels', () => {
  test('case « plus tard » lisible, ligne sans prix repérée, marge folle signalée', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `UX ${uid()}`;
    const created = await apiPost(request, owner, '/pwa/products', { name, unit: 'pièce', price: 0, purchase_price: 0, threshold: 0, stock: 0 });
    await login(page);
    await openMore(page, 'purchases');

    // La case n'est plus étirée : petite case à gauche, texte large à droite.
    const box = await page.locator('#purchaseLater').boundingBox();
    const text = await page.locator('.purchase-later span').boundingBox();
    expect(box!.width, 'ANOMALIE : la case « plus tard » est étirée').toBeLessThan(40);
    expect(text!.width).toBeGreaterThan(150);

    await page.locator('#purchaseOpenProductsBtn').click();
    await page.locator('#purchaseProduct').selectOption(String(created.id));
    await page.locator('#purchaseQty').fill('1');
    await page.locator('#purchaseUnitCost').fill('14424');
    await page.locator('#purchaseAddLineBtn').click();

    const line = page.locator(`[data-purchase-line="${created.id}"]`);
    await expect(line).toHaveClass(/missing-price/);
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();

    // Le bouton mène à la ligne à corriger.
    await page.locator('#purchaseSubmitHint [data-purchase-goto]').click();
    await expect(line.locator('[data-purchase-sale-price]')).toBeFocused();

    // Faute de frappe (zéro en trop) : alerte au lieu d'une marge à 1202 %.
    await line.locator('[data-purchase-sale-price]').fill('187750');
    await expect(line).toContainText(/Marge très élevée/);
    await line.locator('[data-purchase-sale-price]').fill('18775');
    await expect(line).not.toContainText(/Marge très élevée/);
    await expect(line).not.toHaveClass(/missing-price/);
  });
});

test('Accueil : la valeur du stock suit un achat sans recharger la page', async ({ page, request }) => {
  const owner = await apiToken(request);
  const created = await apiPost(request, owner, '/pwa/products', { name: `Val ${uid()}`, unit: 'pièce', price: 2000, purchase_price: 0, threshold: 0, stock: 0 });
  await login(page);
  const before = (await page.locator('#stockIntelligenceValue').innerText()).trim();
  await openMore(page, 'purchases');
  await page.locator('#purchaseOpenProductsBtn').click();
  await page.locator('#purchaseProduct').selectOption(String(created.id));
  await page.locator('#purchaseQty').fill('3');
  await page.locator('#purchaseUnitCost').fill('1000');
  await page.locator('#purchaseAddLineBtn').click();
  await page.locator('#purchasePaymentMode').selectOption('paid');
  await page.locator('#purchaseSubmitBtn').click();
  await page.getByRole('button', { name: /confirmer|valider|enregistrer/i }).last().click();
  await expect(page.locator('#purchaseValidationMessage')).toContainText(/enregistré/i);
  await expect.poll(async () => (await page.locator('#stockIntelligenceValue').innerText()).trim(), {
    message: 'ANOMALIE : la valeur du stock affichée à l’Accueil n’a pas bougé après l’achat', timeout: 10000,
  }).not.toBe(before);
});
