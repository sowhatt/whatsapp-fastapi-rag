import { test, expect, login, openTab, openMore, uid, apiToken, apiPost, SELLER } from './helpers';

/** Lot C — écrans de la PWA (P1, P2, P4, P7, P8, CA4). */

test.describe('Écrans de la PWA', () => {
  test('P2 : le vendeur ne voit ni Fournisseurs, ni Achats, ni Analyse financière', async ({ page }) => {
    await login(page, SELLER);
    await openTab(page, 'more');
    await expect(page.locator('#moreSuppliers')).toBeHidden();
    await expect(page.locator('#morePurchases')).toBeHidden();
    await expect(page.locator('#moreFinancial')).toBeHidden();
    await expect(page.locator('#moreExpenses')).toBeHidden();
    await expect(page.locator('#moreExports')).toBeHidden();
  });

  test('le propriétaire voit les rubriques de gestion et la calculatrice intelligente', async ({ page }) => {
    await login(page);
    await openTab(page, 'more');
    await expect(page.locator('#moreCalculator')).toBeVisible();
    await expect(page.locator('#moreSuppliers')).toBeVisible();
    await expect(page.locator('#morePurchases')).toBeVisible();
    await expect(page.locator('#moreFinancial')).toBeVisible();
    await page.screenshot({ path: '/tmp/out/lot-c-plus.png', fullPage: true });
  });

  test('CA4 : la carte CA ouvre l’analyse financière sur la période choisie', async ({ page }) => {
    await login(page);
    await page.locator('#commercialPeriod').selectOption('week');
    await expect(page.locator('#commercialPeriodRead')).toContainText('mis à jour');
    await page.locator('#statRevenueCard').click();
    await expect(page.locator('#finance')).toBeVisible();
    await expect(page.locator('#financePeriodLabel')).toContainText('Activité du');
    await expect.poll(() => page.evaluate(() => (window as any).document.getElementById('commercialPeriod').value)).toBe('week');
  });

  test('P8 : annulation de vente via la boîte intégrée, motif obligatoire', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = await apiPost(request, token, '/pwa/products',
      { name: `Annul16 ${uid()}`, unit: 'unité', price: 500, purchase_price: 300, threshold: 0, stock: 3 });
    const sale = await apiPost(request, token, '/pwa/sales', {
      occurred_at: new Date().toISOString(), customer_id: null,
      items: [{ product_id: product.id, quantity: 1 }], paid_amount: 500, payment_channel: 'cash',
      due_date: null, offline_sale_id: crypto.randomUUID(),
    });
    const native: string[] = [];
    page.on('dialog', (d) => { native.push(d.type()); void d.dismiss(); });
    await login(page);
    await openTab(page, 'activity');
    await page.locator(`#activity [data-sale-actions="${sale.id}"]`).click();
    await page.locator('#saleCancelBtn').click();
    const box = page.locator('dialog.sale-cancel-dialog');
    await expect(box).toBeVisible();
    await box.getByRole('button', { name: 'Confirmer l’annulation' }).click();
    await expect(box.getByRole('alert')).toContainText('obligatoire');
    await box.locator('#saleCancelReason').fill('Doublon (recette)');
    await box.getByRole('button', { name: 'Confirmer l’annulation' }).click();
    await expect(page.locator('#toast')).toContainText('Vente annulée');
    expect(native).toEqual([]);
  });

  test('P7 : fuseau en liste déroulante, rubriques « Bientôt », champ requis signalé', async ({ page }) => {
    await login(page);
    await openTab(page, 'more');
    await page.locator('#moreSettings').click();
    const tz = page.locator('#settingsTimezone');
    await expect(tz).toHaveJSProperty('tagName', 'SELECT');
    await expect(tz.locator('option[value="Africa/Porto-Novo"]')).toHaveCount(1);
    await expect(tz.locator('option[value="Europe/Paris"]')).toHaveCount(1);
    await expect(tz).not.toHaveValue('');
    await expect(page.locator('.settings-coming')).toContainText('Bientôt');
    await expect(page.locator('.settings-coming')).not.toContainText('›');
    const previous = await page.locator('#settingsBusinessType').inputValue();
    await page.locator('#settingsBusinessType').selectOption('');
    await page.locator('#settingsSaveBtn').click();
    await expect(page.locator('#settingsStatus')).toBeVisible();
    await expect(page.locator('#settingsStatus')).toContainText('obligatoire');
    if (previous) await page.locator('#settingsBusinessType').selectOption(previous);
  });

  test('P1 : écran Dépenses sans défilement horizontal, devise affichée', async ({ page, request }) => {
    const label = `Dépense large ${uid()}`;
    await apiPost(request, await apiToken(request), '/pwa/expenses',
      { entry_type: 'expense', amount: 12500, channel: 'mtn_momo', label, category: 'transport', note: null });
    await login(page);
    await openMore(page, 'expenses');
    await expect(page.locator('#expensesList')).toContainText(label);
    await expect(page.locator('#expensesList')).not.toContainText('devise');
    await expect(page.locator('#expenseAddBtn')).toBeInViewport();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    await page.screenshot({ path: '/tmp/out/lot-c-depenses.png', fullPage: true });
  });
});
