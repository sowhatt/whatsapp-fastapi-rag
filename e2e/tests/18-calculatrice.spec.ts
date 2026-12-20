import { test, expect, login, openTab, uid, apiToken, apiPost, SELLER } from './helpers';
import type { Page } from '@playwright/test';

async function openCalculator(page: Page) {
  await openTab(page, 'more');
  await page.locator('#moreCalculator').click();
  await expect(page.locator('#calculator')).toBeVisible();
}
const press = async (page: Page, keys: string[]) => { for (const k of keys) await page.locator(`#calculator [data-key="${k}"]`).click(); };

test.describe('Calculatrice intelligente', () => {
  test('calcul rapide avec pourcentage : 25 000 + 10 % = 27 500', async ({ page }) => {
    await login(page); await openCalculator(page);
    await press(page, ['2', '5', '000', '+', '1', '0', '%']);
    await expect(page.locator('#calcPreview')).toHaveText(/27[\s  ]?500/);
    await press(page, ['=']);
    await expect(page.locator('#calcDisplay')).toHaveText('27500');
    await press(page, ['C', '1', '2', '×', '2', '5', '0', '0', '=']);
    await expect(page.locator('#calcDisplay')).toHaveText('30000');
  });

  test('remise sur un produit : total, marge et alerte de vente à perte', async ({ page, request }) => {
    const name = `Pagne calc ${uid()}`;
    const p = await apiPost(request, await apiToken(request), '/pwa/products', { name, unit: 'pièce', price: 10000, purchase_price: 7000, threshold: 0, stock: 10 });
    await login(page); await openCalculator(page);
    await page.locator('[data-calc-tab="discount"]').click();
    await page.locator('#discountProduct').selectOption(String(p.id));
    await expect(page.locator('#discountPrice')).toHaveValue('10000');
    await page.locator('#discountQty').fill('3');
    await page.locator('#discountValue').fill('10');
    const result = page.locator('#discountResult');
    await expect(result).toContainText(/À payer\s*27[\s  ]?000/);
    await expect(result).toContainText('Marge restante');
    // Prix final trop bas → vente à perte
    await page.locator('#discountTarget').fill('18000');
    await expect(result).toContainText('Vente à perte');
  });

  test('le vendeur ne voit pas le coût d’achat', async ({ page }) => {
    await login(page, SELLER); await openCalculator(page);
    await page.locator('[data-calc-tab="discount"]').click();
    await expect(page.locator('#discountCostField')).toBeHidden();
  });

  test('devises : le yuan est proposé, euro → franc CFA à la parité fixe', async ({ page }) => {
    await login(page); await openCalculator(page);
    await page.locator('[data-calc-tab="currency"]').click();
    await expect(page.locator('#fxFrom option[value="CNY"]')).toHaveCount(1);
    await page.locator('[data-fx-pair="EUR-SHOP"]').click();
    await page.locator('#fxAmount').fill('100');
    await page.locator('#fxFees').fill('10');
    await page.locator('#fxQty').fill('2');
    await page.locator('#fxForm button[type=submit]').click();
    const out = page.locator('#fxResult');
    await expect(out).toContainText(/65[\s  ]?595,7|65[\s  ]?596/);
    await expect(out).toContainText('Parité fixe');
    await expect(out).toContainText('Coût de revient par unité');
  });

  test('API : le yuan existe et sa conversion passe par l’euro', async ({ request }) => {
    const token = await apiToken(request);
    const ctx = await (await request.get('/pwa/currencies/context', { headers: { Authorization: `Bearer ${token}` } })).json();
    expect(ctx.currencies.map((c: any) => c.code)).toContain('CNY');
    // Sans réseau la source publique répond 503 ; avec réseau la source indique le passage par l'euro.
    const r = await request.post('/pwa/currencies/convert', { headers: { Authorization: `Bearer ${token}` }, data: { amount: '100', from_currency: 'CNY', to_currency: 'XOF' } });
    if (r.ok()) expect((await r.json()).source).toContain('via EUR');
    else expect(r.status()).toBe(503);
    const rates = await (await request.get('/pwa/currencies/rates?base=XOF', { headers: { Authorization: `Bearer ${token}` } }));
    expect(rates.ok(), 'une devise indisponible ne bloque plus la liste des taux').toBeTruthy();
    const eur = (await rates.json()).find((x: any) => x.quote === 'EUR');
    expect(eur.rate).not.toBeNull();
  });
});
