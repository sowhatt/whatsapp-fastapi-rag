import { test, expect, login, openTab, apiToken, apiGet, apiPost, uid, SELLER } from './helpers';

/** Demande de prix : le vendeur demande, le propriétaire accepte, la vente passe une seule fois. */

test.describe.configure({ mode: 'serial' });

test('demande de prix : vendeur demande, propriétaire accepte, usage unique', async ({ page, request }) => {
  const owner = await apiToken(request);
  const seller = await apiToken(request, SELLER);
  const name = `Demande ${uid()}`;
  const product = await apiPost(request, owner, '/pwa/products', {
    name, unit: 'unité', price: 10000, purchase_price: 6000, threshold: 0, stock: 20,
  });
  const H = (t: string) => ({ Authorization: `Bearer ${t}` });
  const sale = (price: number, qty: number, id?: number) => request.post('/pwa/sales', {
    headers: H(seller),
    data: { items: [{ product_id: product.id, quantity: qty, unit_price: price, ...(id ? { price_request_id: id } : {}) }], paid_amount: price * qty },
  });

  // Ouverture de caisse éventuelle pour le vendeur : la vente directe doit être refusée pour le prix.
  const refused = await sale(8500, 2);
  expect(refused.status()).toBe(403);

  const req = await apiPost(request, seller, '/pwa/price-requests',
    { product_id: product.id, quantity: 2, requested_price: 8500, reason: 'Client fidèle' });
  expect(req.status).toBe('pending');
  expect((await sale(8500, 2, req.id)).status()).toBe(403); // pas encore validé

  // Le propriétaire voit la demande dans Plus et l'accepte.
  await login(page);
  await openTab(page, 'more');
  await expect(page.locator('#morePriceRequests')).toBeVisible();
  await page.locator('#morePriceRequests').click();
  const card = page.locator('#priceRequestsList .staff-card', { hasText: name });
  await expect(card).toContainText('Client fidèle');
  await card.locator('[data-pr-approve]').click();
  await expect(card).toContainText('Acceptée');

  // Le vendeur utilise l'accord une fois, pas deux.
  const ok = await sale(8500, 2, req.id);
  expect(ok.ok(), await ok.text()).toBeTruthy();
  expect((await sale(8500, 2, req.id)).status()).toBe(403);

  const report = await apiGet(request, owner, '/pwa/price-changes?days=7');
  const line = report.items.find((i: any) => i.product === name);
  expect(line).toMatchObject({ applied_price: 8500, catalog_price: 10000, reason: 'Client fidèle' });
  expect(line.approved_by).toBeTruthy();
});
