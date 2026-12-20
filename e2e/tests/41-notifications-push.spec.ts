import { test, expect, OWNER, apiToken, apiGet, apiPost, openTab } from './helpers';

test.describe('Notifications push', () => {
  test('le menu Plus propose les notifications avec un état lisible', async ({ page }) => {
    await page.goto('/auth/app');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type="submit"]').click();
    await expect(page.locator('#appView')).toBeVisible({ timeout: 15000 });
    await openTab(page, 'more');
    const item = page.locator('#morePush');
    await expect(item, 'ANOMALIE : pas d’entrée Notifications dans Plus').toBeVisible();
    await expect(page.locator('#pushStatus')).toContainText(/Désactivées|Activées|écran d’accueil|écran d'accueil|Bloquées|navigateur/, { timeout: 8000 });
  });

  test('API : clé publique, abonnement, essai, désabonnement', async ({ request }) => {
    const token = await apiToken(request);
    const info = await apiGet(request, token, '/pwa/push/public-key');
    expect(info.enabled).toBe(true);
    expect(info.public_key.length).toBeGreaterThan(60);

    const endpoint = `https://push.invalide.test/${Date.now()}`;
    const sub = await apiPost(request, token, '/pwa/push/subscribe', {
      endpoint, keys: { p256dh: 'BPfakekeyfakekeyfakekeyfakekey', auth: 'fakeauthkey' },
    });
    expect(sub.subscribed).toBe(true);
    const test = await apiPost(request, token, '/pwa/push/test', {});
    expect(test.sent).toBe(0); // le faux service est injoignable : aucun envoi, mais aucune erreur
    const gone = await apiPost(request, token, '/pwa/push/unsubscribe', { endpoint });
    expect(gone.subscribed).toBe(false);
  });

  test('le service worker gère les notifications', async ({ request }) => {
    const sw = await (await request.get('/auth/sw.js')).text();
    expect(sw).toContain('v120-releve-20261216');
    expect(sw).toContain("addEventListener('push'");
    expect(sw).toContain("addEventListener('notificationclick'");
    const js = await request.get('/auth/push.js?v=2-bilan-20261204');
    expect(js.ok()).toBeTruthy();
  });

  test('la clôture de caisse reste rapide et valide même si le push est injoignable', async ({ request }) => {
    const token = await apiToken(request);
    const endpoint = `https://push.invalide.test/cloture-${Date.now()}`;
    await apiPost(request, token, '/pwa/push/subscribe', {
      endpoint, keys: { p256dh: 'BPfakekeyfakekeyfakekeyfakekey', auth: 'fakeauthkey' },
    });
    const current = await apiGet(request, token, '/pwa/cash/current');
    if (current.session) await apiPost(request, token, '/pwa/cash/close', { counted_cash: current.session.expected_cash, reason: 'reset test' });
    await apiPost(request, token, '/pwa/cash/open', { opening_float: 2000 });
    const closed = await apiPost(request, token, '/pwa/cash/close', { counted_cash: 2000 });
    expect(closed.status).toBe('closed');
    await apiPost(request, token, '/pwa/push/unsubscribe', { endpoint });
  });

  test('vente jusqu’à la rupture et correction de stock : tout aboutit même si le push est injoignable', async ({ request }) => {
    const token = await apiToken(request);
    const endpoint = `https://push.invalide.test/stock-${Date.now()}`;
    await apiPost(request, token, '/pwa/push/subscribe', {
      endpoint, keys: { p256dh: 'BPfakekeyfakekeyfakekeyfakekey', auth: 'fakeauthkey' },
    });
    const name = `Push stock ${Date.now()}`;
    const p = await apiPost(request, token, '/pwa/products', { name, unit: 'u', price: 1000, purchase_price: 500, threshold: 0, stock: 2 });
    const patched = await request.patch(`/pwa/products/${p.id}`, { headers: { Authorization: `Bearer ${token}` }, data: { stock: 1 } });
    expect(patched.ok()).toBeTruthy();
    const sale = await apiPost(request, token, '/pwa/sales', { items: [{ product_id: p.id, quantity: 1 }], paid_amount: 1000 });
    expect(sale.status).toBe('paid');
    const after = (await apiGet(request, token, '/pwa/products')).find((x: any) => x.id === p.id);
    expect(after.stock).toBe(0);
    await apiPost(request, token, '/pwa/push/unsubscribe', { endpoint });
  });
});
