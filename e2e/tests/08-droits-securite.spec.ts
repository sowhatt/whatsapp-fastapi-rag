import { test, expect, login, openMore, openTab, uid, apiToken, apiPost, SELLER, OWNER } from './helpers';

test.describe('Droits du vendeur (rôle SELLER)', () => {
  test('le vendeur n’a pas accès à la gestion des produits (Plus) ; modification et réappro refusés par l’API', async ({ page, request }) => {
    const owner = await apiToken(request);
    const p = await apiPost(request, owner, '/pwa/products', { name: `Droits recette ${uid()}`, unit: 'unité', price: 500, purchase_price: 300, threshold: 1, stock: 5 });
    await login(page, SELLER);
    await openTab(page, 'more');
    await expect(page.locator('#moreProducts')).toBeHidden();
    const seller = await apiToken(request, SELLER);
    const patch = await request.patch(`/pwa/products/${p.id}`, { headers: { Authorization: `Bearer ${seller}` }, data: { price: 1 } });
    expect(patch.status()).toBe(403);
  });

  test('le vendeur ne peut pas annuler une vente', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = await apiPost(request, token, '/pwa/products', { name: `Droits2 ${uid()}`, unit: 'unité', price: 500, purchase_price: 300, threshold: 1, stock: 5 });
    const sale = await apiPost(request, token, '/pwa/sales', {
      occurred_at: new Date().toISOString(), customer_id: null, items: [{ product_id: product.id, quantity: 1 }],
      paid_amount: 500, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(),
    });
    await login(page, SELLER);
    await openTab(page, 'activity');
    await page.locator(`#activity [data-sale-actions="${sale.id}"]`).click();
    await expect(page.locator('#saleActionSheet')).toBeVisible();
    await expect(page.locator('#saleCancelBtn')).toBeHidden();
  });

  test('API : le vendeur reçoit 403 sur les actions réservées', async ({ request }) => {
    const sellerToken = await apiToken(request, SELLER);
    const h = { Authorization: `Bearer ${sellerToken}` };
    const product = await request.post('/pwa/products', { headers: h, data: { name: `Interdit ${uid()}`, unit: 'u', price: 1, purchase_price: 1, threshold: 0, stock: 1 } });
    expect(product.status()).toBe(403);
    const expense = await request.post('/pwa/expenses', { headers: h, data: { entry_type: 'expense', amount: 100, channel: 'cash', label: 'x', category: 'autre' } });
    expect(expense.status()).toBe(403);
    const purchases = await request.get('/pwa/purchases', { headers: h });
    expect(purchases.status()).toBe(403);
  });
});

test.describe('Sécurité de l’API', () => {
  for (const path of ['/pwa/products', '/pwa/sales', '/pwa/customers', '/pwa/expenses', '/pwa/finance/overview?period=month']) {
    test(`sans jeton : ${path} → 401`, async ({ request }) => {
      expect((await request.get(path)).status()).toBe(401);
    });
  }

  test('jeton falsifié refusé', async ({ request }) => {
    const r = await request.get('/pwa/products', { headers: { Authorization: 'Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.faux' } });
    expect(r.status()).toBe(401);
  });

  test('les routes d’administration ne sont pas ouvertes', async ({ request }) => {
    expect((await request.post('/admin/truncate-db')).status()).toBeGreaterThanOrEqual(401);
    const env = await request.get('/debug/env');
    expect(env.status(), '/debug/env ne doit pas être public').not.toBe(200);
  });

  test('mot de passe : pas de message différent pour numéro inconnu et mauvais mot de passe', async ({ request }) => {
    const a = await request.post('/auth/login', { data: { whatsapp_number: OWNER.phone, password: 'mauvais-mdp' } });
    const b = await request.post('/auth/login', { data: { whatsapp_number: '22900000000', password: 'mauvais-mdp' } });
    expect(a.status()).toBe(b.status());
    expect(await a.text()).toBe(await b.text());
  });
});

test.describe('PWA', () => {
  test('manifeste et service worker disponibles', async ({ page, request }) => {
    await page.goto('/auth/app');
    const manifestHref = await page.locator('link[rel="manifest"]').getAttribute('href');
    expect(manifestHref).toBeTruthy();
    const manifest = await request.get(new URL(manifestHref!, page.url()).toString());
    expect(manifest.ok()).toBeTruthy();
    const json = await manifest.json();
    expect(json.name || json.short_name).toBeTruthy();
    expect(json.start_url).toBeTruthy();
    await login(page);
    await expect.poll(() => page.evaluate(async () => !!(await navigator.serviceWorker.getRegistration())), { timeout: 15_000 }).toBe(true);
  });

  test('aucun appel API non authentifié au chargement de l’écran de connexion', async ({ page }) => {
    const unauthorized: string[] = [];
    page.on('response', (r) => { if (r.status() === 401) unauthorized.push(r.url().replace(/^https?:\/\/[^/]+/, '')); });
    await page.goto('/auth/app');
    await page.waitForLoadState('networkidle');
    expect(unauthorized, 'ANOMALIE : appels API envoyés avant connexion').toEqual([]);
  });
});
