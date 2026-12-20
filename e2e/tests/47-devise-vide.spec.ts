import { test, expect, login, apiToken, apiPost, uid } from './helpers';
test.use({ viewport: { width: 393, height: 727 } });
test('une vente sans devise ne casse pas les chiffres de l’Accueil, le bandeau prévient', async ({ page, request }) => {
  const o = await apiToken(request);
  await apiPost(request, o, '/pwa/products', { name: `Prod ${uid()}`, unit: 'pièce', price: 26500, purchase_price: 10000, threshold: 1, stock: 5 });
  await login(page);
  await page.route('**/pwa/finance/overview**', async route => {
    const res = await route.fetch(); const j = await res.json();
    j.data_quality = { ...(j.data_quality || {}), unknown_currency_count: 2, complete: false };
    await route.fulfill({ response: res, json: j });
  });
  await page.reload(); await page.waitForTimeout(1200);
  const txt = await page.locator('#statRevenue').innerText();
  expect(txt).not.toContain('devise non qualifiée');
  expect(txt).toMatch(/F\s?CFA|FCFA|XOF/);
  await expect(page.locator('#financeQuality')).toContainText('sans devise');
});
