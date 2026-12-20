import { test, expect, login, openMore, apiToken, apiPost, uid } from './helpers';

test('catégories : classer en lot, filtrer, renommer, supprimer', async ({ page, request }) => {
  const owner = await apiToken(request);
  const tag = uid();
  const names = [`Robe ${tag}`, `Chemise ${tag}`, `Short ${tag}`];
  const made: any[] = [];
  for (const name of names) made.push(await apiPost(request, owner, '/pwa/products', { name, unit: 'pièce', price: 5000, purchase_price: 2000, threshold: 1, stock: 4 }));

  await login(page);
  await page.setViewportSize({ width: 393, height: 900 });
  await openMore(page, 'products');
  await page.locator('#categoryManageOpen').click();
  await expect(page.locator('#categoryManagerSheet')).toBeVisible();

  // Créer deux catégories
  for (const c of [`Femme ${tag}`, `Homme ${tag}`]) {
    await page.locator('#categoryNewName').fill(c);
    await page.locator('#categoryNewAdd').click();
    await expect(page.locator('#categoryManagerList')).toContainText(c);
  }

  // Classer Robe + Short dans Femme
  await page.locator('#categoryClassifySearch').fill(tag);
  await page.locator('#categoryClassifyTarget').selectOption({ label: `Femme ${tag}` });
  await page.locator(`[data-pcat-pick="${made[0].id}"]`).check();
  await page.locator(`[data-pcat-pick="${made[2].id}"]`).check();
  await expect(page.locator('#categoryClassifyGo')).toContainText('Classer 2 produits');
  await page.locator('#categoryClassifyGo').click();
  await expect(page.locator('#categoryManagerList')).toContainText('2 produits');

  await page.locator('#categoryManagerClose').click();
  await page.locator('#productSearch').fill(tag);

  // Filtre : Femme -> 2 produits, Sans catégorie -> 1
  await page.locator('#productCategoryBar .pcat-chip', { hasText: `Femme ${tag}` }).click();
  await expect(page.locator('#productList .product-stock-row')).toHaveCount(2);
  await expect(page.locator('#productList')).toContainText(`Robe ${tag}`);
  await expect(page.locator('#productList')).not.toContainText(`Chemise ${tag}`);
  await page.locator('#productCategoryBar .pcat-chip', { hasText: 'Sans catégorie' }).click();
  await expect(page.locator('#productList')).toContainText(`Chemise ${tag}`);
  await page.locator('#productCategoryBar .pcat-chip', { hasText: 'Tous' }).click();
  await expect(page.locator('#productList .product-stock-row')).toHaveCount(3);

  // Renommer puis supprimer : les produits restent
  await page.locator('#categoryManageOpen').click();
  const row = page.locator('.pcat-row', { hasText: `Femme ${tag}` });
  await row.getByRole('button', { name: 'Renommer' }).click();
  await page.locator('[data-pcat-rename-input]').fill(`Dames ${tag}`);
  await page.getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.locator('#categoryManagerList')).toContainText(`Dames ${tag}`);
  await page.locator('.pcat-row', { hasText: `Dames ${tag}` }).getByRole('button', { name: 'Supprimer' }).click();
  await page.getByRole('button', { name: 'Confirmer' }).click();
  await expect(page.locator('#categoryManagerList')).not.toContainText(`Dames ${tag}`);
  await page.locator('#categoryManagerClose').click();
  await expect(page.locator('#productList .product-stock-row')).toHaveCount(3);

  // Doublon refusé
  const dup = await request.post('/pwa/categories', { headers: { Authorization: `Bearer ${owner}` }, data: { name: `homme ${tag}` } });
  expect(dup.status()).toBe(400);
});
