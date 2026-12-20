import { test, expect, login, openMore, uid, apiToken, apiPost } from './helpers';

/** Parcours d'achat : prix 0 refusé, bouton explicite, ligne modifiable, variation de coût. */

test.describe('Parcours achat', () => {
  test('bouton bloqué avec explication, prix 0 refusé, ligne modifiable, variation de coût', async ({ page, request }) => {
    const owner = await apiToken(request);
    const name = `Achat parcours ${uid()}`;
    await apiPost(request, owner, '/pwa/products', { name, unit: 'carton', price: 3000, purchase_price: 1000, threshold: 1, stock: 2 });

    await login(page);
    await openMore(page, 'purchases');
    await page.locator('#purchaseOpenProductsBtn').click();

    // Vocabulaire d'achat (pas de « panier » pour du stock déjà acheté)
    await expect(page.locator('#purchaseFormTitle')).toHaveText('Enregistrer un achat');
    await expect(page.locator('#purchases')).not.toContainText(/panier/i);
    // Aucun produit : bouton inactif + raison affichée
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();
    await expect(page.locator('#purchaseSubmitHint')).toContainText('Ajoute au moins un produit');

    await page.locator('#purchaseProductSearch').fill(name);
    await page.locator('#purchaseProduct').selectOption({ label: new RegExp(name) as any }).catch(async () => {
      const id = await page.locator('#purchaseProduct option', { hasText: name }).first().getAttribute('value');
      await page.locator('#purchaseProduct').selectOption(id!);
    });

    // Prix 0 refusé
    await page.locator('#purchaseQty').fill('3');
    await page.locator('#purchaseUnitCost').fill('0');
    await page.locator('#purchaseAddLineBtn').click();
    await expect(page.locator('#purchaseValidationMessage')).toContainText('0 fausserait');
    await expect(page.locator('#purchaseCart .purchase-line')).toHaveCount(0);

    // Prix en hausse de 50 % : ligne ajoutée avec l'écart affiché
    await page.locator('#purchaseUnitCost').fill('1500');
    await page.locator('#purchaseAddLineBtn').click();
    const line = page.locator('#purchaseCart .purchase-line', { hasText: name });
    await expect(line).toBeVisible();
    await expect(line).toContainText('hausse de 50 %');

    // Tout payé : bouton actif ; à crédit sans fournisseur : bloqué avec raison
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await expect(page.locator('#purchaseSubmitBtn')).toBeEnabled();
    await page.locator('#purchasePaymentMode').selectOption('credit');
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();
    await expect(page.locator('#purchaseSubmitHint')).toContainText('fournisseur');

    // Modifier la ligne : elle revient dans le formulaire
    await line.getByRole('button', { name: 'Modifier' }).click();
    await expect(page.locator('#purchaseCart .purchase-line')).toHaveCount(0);
    await expect(page.locator('#purchaseQty')).toHaveValue('3');
    await expect(page.locator('#purchaseUnitCost')).toHaveValue('1500');
    await page.locator('#purchaseQty').fill('4');
    await page.locator('#purchaseAddLineBtn').click();
    await expect(page.locator('#purchaseCart .purchase-line', { hasText: name })).toContainText('4');
  });

  test('API : un prix d’achat à 0 est refusé', async ({ request }) => {
    const owner = await apiToken(request);
    const p = await apiPost(request, owner, '/pwa/products', { name: `Zero cout ${uid()}`, unit: 'unité', price: 500, purchase_price: 300, threshold: 0, stock: 1 });
    const res = await request.post('/pwa/purchases', {
      headers: { Authorization: `Bearer ${owner}` },
      data: { idempotency_key: 'zero-' + uid(), items: [{ product_id: p.id, quantity: 2, unit_cost: 0 }], paid_amount: 0, payment_channel: 'cash' },
    });
    expect(res.status()).toBe(400);
    expect(await res.text()).toContain('0');
  });
});
