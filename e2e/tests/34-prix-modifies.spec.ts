import { test, expect, login, openTab, apiToken, apiGet, apiPost, uid, SELLER } from './helpers';

/** Trace des prix modifiés : qui a vendu à un autre prix que le catalogue, et pourquoi. */

test.describe.configure({ mode: 'serial' });

test('prix modifiés : vente tracée, écran visible au propriétaire, refusé au vendeur', async ({ page, request }) => {
  const owner = await apiToken(request);
  const name = `Trace ${uid()}`;
  const product = await apiPost(request, owner, '/pwa/products', {
    name, unit: 'unité', price: 10000, purchase_price: 6000, threshold: 0, stock: 20,
  });

  // Vente à prix catalogue : absente de l'écran. Vente à 8 500 avec motif : présente.
  await apiPost(request, owner, '/pwa/sales', {
    items: [{ product_id: product.id, quantity: 1 }], paid_amount: 10000,
  });
  await apiPost(request, owner, '/pwa/sales', {
    items: [{ product_id: product.id, quantity: 2, unit_price: 8500, price_reason: 'Client fidèle' }],
    paid_amount: 17000,
  });

  const report = await apiGet(request, owner, '/pwa/price-changes?days=7');
  const mine = report.items.filter((i: any) => i.product === name);
  expect(mine).toHaveLength(1);
  expect(mine[0]).toMatchObject({
    catalog_price: 10000, applied_price: 8500, quantity: 2, gap: -3000, reason: 'Client fidèle', below_cost: false,
  });

  // Le propriétaire voit l'écran dans Plus.
  await login(page);
  await openTab(page, 'more');
  await page.locator('#morePriceChanges').click();
  await expect(page.locator('#priceChanges')).toBeVisible();
  await expect(page.locator('#priceChangesList')).toContainText(name);
  await expect(page.locator('#priceChangesList')).toContainText('Client fidèle');

  // Le vendeur n'a ni l'entrée de menu ni l'accès à l'API.
  const seller = await apiToken(request, SELLER);
  const refused = await request.get('/pwa/price-changes', { headers: { Authorization: `Bearer ${seller}` } });
  expect(refused.status()).toBe(403);
});
