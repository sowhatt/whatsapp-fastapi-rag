import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';

test.describe('Achats fournisseurs', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('achat payé : le stock augmente', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Farine recette ${uid()}`;
    const supplier = `Grossiste recette ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name, unit: 'sac', price: 15000, purchase_price: 12000, threshold: 1, stock: 2 });
    await apiPost(request, token, '/pwa/suppliers', { name: supplier, phone: '22965000000' });
    await page.reload();

    await openMore(page, 'purchases');
    await page.locator('#purchaseOpenProductsBtn').click();
    await expect(page.locator('#purchaseProductEditor')).toBeVisible();
    await page.locator('#purchaseProductSearch').fill(name);
    await page.locator('#purchaseProduct').selectOption({ label: new RegExp(name) as any }).catch(async () => {
      const value = await page.locator('#purchaseProduct option', { hasText: name }).first().getAttribute('value');
      await page.locator('#purchaseProduct').selectOption(value!);
    });
    await page.locator('#purchaseQty').fill('5');
    await page.locator('#purchaseUnitCost').fill('12000');
    await page.locator('#purchaseAddLineBtn').click();
    await expect(page.locator('#purchaseCart')).toContainText(name);

    const supplierValue = await page.locator('#purchaseSupplier option', { hasText: supplier }).first().getAttribute('value');
    await page.locator('#purchaseSupplier').selectOption(supplierValue!);
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await page.locator('#purchaseSubmitBtn').click();

    const dialog = page.locator('dialog.commercial-confirm');
    if (await dialog.isVisible().catch(() => false) || await dialog.waitFor({ timeout: 3000 }).then(() => true, () => false)) {
      await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
    }
    await expect.poll(async () => Number((await findProduct(request, token, name)).stock), { timeout: 15_000 }).toBe(7);
  });

  test('achat sans produit : refusé', async ({ page }) => {
    await openMore(page, 'purchases');
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();
    await expect(page.locator('#purchaseSubmitHint')).toContainText('Ajoute au moins un produit');
  });
});

test.describe('Dépenses', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('enregistrer une dépense : elle apparaît dans la liste et le total', async ({ page, request }) => {
    const label = `Taxi recette ${uid()}`;
    await openMore(page, 'expenses');
    await page.locator('#expenseAddBtn').click();
    await expect(page.locator('#expenseFormCard')).toBeVisible();
    await page.locator('#expenseAmount').fill('3500');
    await page.locator('#expenseCategory').selectOption('transport');
    await page.locator('#expenseLabel').fill(label);
    await page.locator('#expenseChannel').selectOption('cash');
    await page.locator('#expenseSubmitBtn').click();
    await expect(page.locator('#expenseFormCard')).toBeHidden();

    // 1) Enregistrée côté serveur
    await expect.poll(async () => {
      const list = await apiGet(request, await apiToken(request), '/pwa/expenses');
      return (list as any[]).find((x) => x.label === label)?.amount;
    }).toBe(3500);

    // 2) Visible immédiatement dans la liste, sans recharger l'écran
    await expect(page.locator('#expensesList'), 'ANOMALIE : la dépense n’apparaît pas après enregistrement').toContainText(label);
  });

  test('une dépense enregistrée reste visible après réouverture de l’écran', async ({ page, request }) => {
    const label = `Loyer recette ${uid()}`;
    await apiPost(request, await apiToken(request), '/pwa/expenses',
      { entry_type: 'expense', amount: 50000, channel: 'cash', label, category: 'loyer', note: null });
    await page.reload();
    await openMore(page, 'expenses');
    await expect(page.locator('#expensesList')).toContainText(label);
  });

  test('dépense sans canal de paiement : refusée', async ({ page }) => {
    await openMore(page, 'expenses');
    await page.locator('#expenseAddBtn').click();
    await page.locator('#expenseAmount').fill('1000');
    await page.locator('#expenseLabel').fill(`Sans canal ${uid()}`);
    await page.locator('#expenseSubmitBtn').click();
    expect(await page.locator('#expenseChannel').evaluate((el: HTMLSelectElement) => el.validity.valid)).toBe(false);
  });

  test('montant nul ou négatif : refusé', async ({ page, request }) => {
    const label = `Négative ${uid()}`;
    await openMore(page, 'expenses');
    await page.locator('#expenseAddBtn').click();
    await page.locator('#expenseAmount').fill('-500');
    await page.locator('#expenseLabel').fill(label);
    await page.locator('#expenseChannel').selectOption('cash');
    await page.locator('#expenseSubmitBtn').click();
    await page.waitForTimeout(1500);
    const list = await apiGet(request, await apiToken(request), '/pwa/expenses');
    const items = Array.isArray(list) ? list : (list.items ?? list.expenses ?? []);
    expect(items.some((x: any) => (x.label ?? x.description) === label)).toBe(false);
  });
});
