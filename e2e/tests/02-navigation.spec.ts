import { test, expect, login, openTab, openMore } from './helpers';

test.describe('Navigation', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('les onglets du bas ouvrent chacun leur écran', async ({ page }) => {
    for (const tab of ['sales', 'activity', 'more', 'dashboard'] as const) {
      await openTab(page, tab);
    }
  });

  test('l’accueil affiche les indicateurs et les actions rapides', async ({ page }) => {
    await expect(page.locator('#statSalesCard')).toBeVisible();
    await expect(page.locator('#statCustomerDebtCard')).toBeVisible();
    await expect(page.locator('#statSupplierDebtCard')).toBeVisible();
    await expect(page.locator('#quickAddSale')).toBeVisible();
    await expect(page.locator('#quickAddExpense')).toBeVisible();
  });

  for (const panel of ['products', 'customers', 'suppliers', 'expenses', 'purchases', 'currencies']) {
    test(`menu Plus → ${panel}`, async ({ page }) => {
      await openMore(page, panel);
    });
  }

  test('action rapide « Nouvelle vente » ouvre la caisse', async ({ page }) => {
    await page.locator('#quickAddSale').click();
    await expect(page.locator('#sales')).toBeVisible();
  });

  test('aucune erreur serveur (5xx) pendant la navigation', async ({ page }) => {
    const failures: string[] = [];
    page.on('response', (r) => { if (r.status() >= 500) failures.push(`${r.status()} ${r.url()}`); });
    for (const tab of ['sales', 'activity', 'more', 'dashboard'] as const) await openTab(page, tab);
    for (const panel of ['products', 'customers', 'suppliers', 'expenses', 'purchases']) await openMore(page, panel);
    await page.waitForLoadState('networkidle');
    expect(failures).toEqual([]);
  });
});
