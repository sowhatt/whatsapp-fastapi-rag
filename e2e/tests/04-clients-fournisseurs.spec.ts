import { test, expect, login, openMore, uid, apiToken, apiGet } from './helpers';

test.describe('Clients et fournisseurs', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('créer un client', async ({ page, request }) => {
    const name = `Client recette ${uid()}`;
    await openMore(page, 'customers');
    await page.locator('#customerName').fill(name);
    await page.locator('#customerPhone').fill('22961000000');
    await page.locator('#customerForm button[type=submit]').click();
    await expect(page.locator('#customerList')).toContainText(name);
    const list = await apiGet(request, await apiToken(request), '/pwa/customers');
    expect((list as any[]).some((c) => c.name === name)).toBe(true);
  });

  test('créer un fournisseur', async ({ page, request }) => {
    const name = `Fournisseur recette ${uid()}`;
    await openMore(page, 'suppliers');
    await page.locator('#supplierName').fill(name);
    await page.locator('#supplierPhone').fill('22962000000');
    await page.locator('#supplierSubmitBtn').click();
    await expect(page.locator('#supplierList')).toContainText(name);
    const list = await apiGet(request, await apiToken(request), '/pwa/suppliers');
    expect((list as any[]).some((s) => s.name === name)).toBe(true);
  });

  test('client sans nom refusé', async ({ page }) => {
    await openMore(page, 'customers');
    await page.locator('#customerName').fill('');
    await page.locator('#customerForm button[type=submit]').click();
    expect(await page.locator('#customerName').evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
  });
});
