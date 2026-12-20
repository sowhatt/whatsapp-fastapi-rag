import { test, expect, login, openTab, apiToken, apiGet, apiPost, uid, SELLER } from './helpers';

/** Stock 360 fiabilisé : recherche, feu surstock, écart tracé, coûts masqués au vendeur, stock restant au panier. */

test.describe.configure({ mode: 'serial' });

test('stock 360 : recherche, surstock, correction tracée, coûts masqués au vendeur', async ({ page, request }) => {
  const owner = await apiToken(request);
  const H = (t: string) => ({ Authorization: `Bearer ${t}` });
  const tag = uid();
  const dormant = await apiPost(request, owner, '/pwa/products', {
    name: `Dormant ${tag}`, unit: 'unité', price: 2000, purchase_price: 1000, threshold: 0, stock: 40,
  });
  const other = await apiPost(request, owner, '/pwa/products', {
    name: `Autre ${tag}`, unit: 'unité', price: 1500, purchase_price: 900, threshold: 0, stock: 6,
  });

  // Correction depuis la fiche produit : doit laisser un mouvement, donc aucun écart.
  const patch = await request.patch(`/pwa/products/${other.id}`, { headers: H(owner), data: { stock: 4 } });
  expect(patch.ok(), await patch.text()).toBeTruthy();

  const s360 = await apiGet(request, owner, '/pwa/stock/360');
  expect(s360.costs_visible).toBe(true);
  const dormantLine = s360.items.find((i: any) => i.product_id === dormant.id);
  // Produit neuf : « Nouveau », jamais classé surstock avant 14 jours (le cas dormant est couvert côté Python).
  expect(dormantLine).toMatchObject({ status: 'new', traffic_light: 'green' });
  const otherLine = s360.items.find((i: any) => i.product_id === other.id);
  expect(otherLine).toMatchObject({ current_stock: 4, adjustments: -2, unexplained_gap: 0 });

  // Le propriétaire cherche un produit précis dans l'écran Stock.
  await login(page);
  await page.setViewportSize({ width: 430, height: 1400 });
  await openTab(page, 'dashboard');
  await page.locator('#statLowStockCard').click();
  await expect(page.locator('#stockIntelligence')).toBeVisible();
  await page.locator('#stockSearch').fill(`dormant ${tag}`);
  await expect(page.locator('#stock360Body tr')).toHaveCount(1);
  await expect(page.locator('#stock360Body')).toContainText(`Dormant ${tag}`);
  await expect(page.locator('#stock360CostValue')).toBeVisible();
  await page.locator('#stockSearch').fill('zzz-introuvable');
  await expect(page.locator('#stock360Body')).toContainText('Aucun produit ne correspond');

  // Le vendeur voit le stock mais ni les coûts ni les marges.
  const seller = await apiToken(request, SELLER);
  const sellerView = await apiGet(request, seller, '/pwa/stock/360');
  expect(sellerView.costs_visible).toBe(false);
  expect(sellerView.summary.cost_value).toBeNull();
  expect(sellerView.summary.potential_margin).toBeNull();
  expect(sellerView.items.every((i: any) => i.purchase_price === null && i.cost_value === null)).toBe(true);
  expect(sellerView.summary.retail_value).toBeGreaterThan(0);
  const sellerIntel = await apiGet(request, seller, '/pwa/stock/intelligence');
  expect(sellerIntel.summary.stock_value).toBeNull();
});
