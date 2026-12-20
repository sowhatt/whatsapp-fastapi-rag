import { test, expect, login, openTab, uid, apiToken, apiPost, SELLER } from './helpers';

/** Rôles : droits fins sur codes-barres, prix, stock, paramètres, dépenses. */

const auth = (t: string) => ({ Authorization: `Bearer ${t}` });

test.describe('Rôles et droits', () => {
  test('vendeur : pas de code-barres, de prix, de dépense ni de paramètre', async ({ request }) => {
    const owner = await apiToken(request);
    const seller = await apiToken(request, SELLER);
    const p = await apiPost(request, owner, '/pwa/products', {
      name: `Droits ${uid()}`, unit: 'unité', price: 15000, purchase_price: 9000, threshold: 0, stock: 4,
    });

    const assoc = await request.post(`/pwa/catalog/barcode/2900000000017/associate`, {
      headers: auth(seller), data: { product_id: p.id },
    });
    expect(assoc.status()).toBe(403);
    const internal = await request.post(`/pwa/products/${p.id}/internal-barcode`, { headers: auth(seller) });
    expect(internal.status()).toBe(403);
    const price = await request.patch(`/pwa/products/${p.id}`, { headers: auth(seller), data: { price: 500 } });
    expect(price.status()).toBe(403);
    const settings = await request.patch('/pwa/settings/commerce', { headers: auth(seller), data: { shop_name: 'Piratage', business_type: 'general_retail' } });
    expect(settings.status()).toBe(403);
    const expense = await request.post('/pwa/expenses', {
      headers: auth(seller), data: { entry_type: 'expense', amount: 1000, label: 'Test', channel: 'cash' },
    });
    expect(expense.status()).toBe(403);
  });

  test('gérant : prix modifiables ; formulaire complet renvoyé à l’identique accepté', async ({ request }) => {
    const owner = await apiToken(request);
    const phone = `2299${Math.floor(1e7 + Math.random() * 8e7)}`;
    const created = await request.post('/pwa/staff', {
      headers: auth(owner), data: { full_name: 'Gérant Droits', phone_number: phone, password: 'Recette2026!', role: 'MANAGER' },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const manager = await apiToken(request, { phone, password: 'Recette2026!' } as any);
    const p = await apiPost(request, owner, '/pwa/products', {
      name: `Prix ${uid()}`, unit: 'unité', price: 2000, purchase_price: 1200, threshold: 0, stock: 3,
    });
    const r = await request.patch(`/pwa/products/${p.id}`, { headers: auth(manager), data: { price: 2500 } });
    expect(r.ok(), await r.text()).toBeTruthy();
    expect((await r.json()).price).toBe(2500);
  });

  test('PWA vendeur : pas de bouton de réassort sur les produits', async ({ page }) => {
    await login(page, SELLER);
    await openTab(page, 'dashboard');
    await expect(page.locator('[data-restock-product]')).toHaveCount(0);
  });
});
