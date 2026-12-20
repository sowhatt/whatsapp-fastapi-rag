import { test, expect, login, openTab, uid, apiToken, apiPost } from './helpers';

/** Caisse : pas de rupture dans le Top 10, et on peut retirer un produit depuis sa carte. */

test('caisse : rupture absente du Top 10, retrait depuis la carte sans passer par le panier', async ({ page, request }) => {
  const owner = await apiToken(request);
  const ok = `Top dispo ${uid()}`;
  const out = `Top rupture ${uid()}`;
  await apiPost(request, owner, '/pwa/products', { name: ok, unit: 'unité', price: 1000, purchase_price: 600, threshold: 0, stock: 10 });
  await apiPost(request, owner, '/pwa/products', { name: out, unit: 'unité', price: 1000, purchase_price: 600, threshold: 0, stock: 0 });

  await login(page);
  await openTab(page, 'sales');

  // Le produit en rupture n'est pas dans le Top 10
  await expect(page.locator('#expressFrequentGrid', { hasText: out })).toHaveCount(0);

  // Recherche : il reste trouvable, marqué en rupture
  await page.locator('#expressSearch').fill(out);
  await expect(page.locator('#expressSuggestions')).toContainText('Rupture');
  await page.locator('#expressSearch').fill(ok);
  await page.locator('#expressSuggestions [data-add-product]', { hasText: ok }).first().click();

  // Carte sélectionnée : − n + directement dessus (la recherche garde la carte visible)
  const card = page.locator('.express-product:visible', { hasText: ok }).first();
  await expect(card.locator('.express-stepper b')).toHaveText('1');
  await card.locator('[data-cart-plus]').click();
  await card.locator('[data-cart-plus]').click();
  await expect(card.locator('.express-stepper b')).toHaveText('3');
  await card.locator('[data-cart-minus]').click();
  await expect(card.locator('.express-stepper b')).toHaveText('2');
  await card.locator('[data-cart-minus]').click();
  await card.locator('[data-cart-minus]').click();
  // Retiré du panier sans l'avoir ouvert : la carte redevient « + Ajouter »
  await expect(card.locator('.express-add')).toContainText('Ajouter');
  await expect(page.locator('#expressCart .express-line', { hasText: ok })).toHaveCount(0);
});
