import { test, expect, login, openMore, uid, apiToken } from './helpers';

test.describe('Dépenses : catégorie reconnue', () => {
  test('« Facture restaurant » est classée en Restauration à la saisie', async ({ page }) => {
    await login(page);
    await openMore(page, 'expenses');
    await page.locator('#expenseAddBtn').click();
    await page.locator('#expenseAmount').fill('18500');
    await page.locator('#expenseLabel').fill('Facture restaurant');
    await expect(page.locator('#expenseCategory')).toHaveValue('restauration');
    await expect(page.locator('#expenseCategoryHelp')).toContainText('Restauration');
  });

  test('un choix fait à la main n’est pas écrasé', async ({ page }) => {
    await login(page);
    await openMore(page, 'expenses');
    await page.locator('#expenseAddBtn').click();
    await page.locator('#expenseCategory').selectOption('salaire');
    await page.locator('#expenseLabel').fill('Repas offert au gardien');
    await page.waitForTimeout(900);
    await expect(page.locator('#expenseCategory')).toHaveValue('salaire');
  });

  for (const [text, code] of [['Repas au maquis', 'restauration'], ['Taxi zémidjan', 'transport'], ['Recharge SBEE', 'electricite'], ['Plein d’essence', 'carburant']]) {
    test(`API : « ${text} » → ${code}`, async ({ request }) => {
      const r = await request.get('/pwa/expenses/categorize?text=' + encodeURIComponent(text), { headers: { Authorization: `Bearer ${await apiToken(request)}` } });
      expect((await r.json()).category).toBe(code);
    });
  }

  test('API : dépense envoyée sans catégorie → catégorie déduite du libellé', async ({ request }) => {
    const token = await apiToken(request);
    const label = `Déjeuner client ${uid()}`;
    const r = await request.post('/pwa/expenses', { headers: { Authorization: `Bearer ${token}` }, data: { entry_type: 'expense', amount: 7000, channel: 'cash', label } });
    expect(r.ok()).toBeTruthy();
    expect((await r.json()).category).toBe('restauration');
  });
});
