import { test, expect, login, openTab, apiToken, apiPost, uid } from './helpers';

test('Stock 360 : le bouton Historique ouvre les mouvements du produit', async ({ page, request }) => {
  const owner = await apiToken(request);
  const tag = uid();
  const p = await apiPost(request, owner, '/pwa/products', { name: `Hist ${tag}`, unit: 'unité', price: 2000, purchase_price: 1000, threshold: 0, stock: 12 });
  const H = { Authorization: `Bearer ${owner}` };
  const r = await request.patch(`/pwa/products/${p.id}`, { headers: H, data: { stock: 9 } });
  expect(r.ok(), await r.text()).toBeTruthy();

  await login(page);
  await page.setViewportSize({ width: 430, height: 1400 });
  await openTab(page, 'dashboard');
  await page.locator('#statLowStockCard').click();
  await page.locator('#stockSearch').fill(`hist ${tag}`);
  await expect(page.locator('#stock360Body tr')).toHaveCount(1);
  await page.locator(`[data-stock-history="${p.id}"]`).click();
  await expect(page.locator('#stockHistorySheet')).toBeVisible();
  await expect(page.locator('#stockHistoryTitle')).toContainText(`Hist ${tag}`);
  await expect(page.locator('#stockHistoryList li').first()).toBeVisible();
  await page.locator('#stockHistoryCloseBtn').click();
  await expect(page.locator('#stockHistorySheet')).toBeHidden();
  expect(await page.locator('#stockHistorySheet').count()).toBe(1);
});
