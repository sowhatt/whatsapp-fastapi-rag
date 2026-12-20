import { test, expect, login, openMore, openTab, uid, apiToken, apiPost, apiGet } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Lot G : Stock intelligent (feu, nouveaux, annulations 360) et erreur Dépenses. */

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

async function sell(request: APIRequestContext, token: string, productId: number, quantity: number, price: number) {
  return apiPost(request, token, '/pwa/sales', {
    occurred_at: new Date().toISOString(),
    customer_id: null,
    items: [{ product_id: productId, quantity }],
    paid_amount: quantity * price,
    payment_channel: 'cash',
    due_date: null,
    offline_sale_id: crypto.randomUUID(),
  });
}

test.describe('Stock intelligent : finitions', () => {
  test('feu cohérent, compteur Nouveaux et annulations dans le 360', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `LotG ${uid()}`;
    const p = await apiPost(request, token, '/pwa/products', {
      name, unit: 'unité', price: 2000, purchase_price: 1000, threshold: 1, stock: 8,
    });
    expect(p.created_at, 'created_at exposé par l’API produit').toBeTruthy();
    // Produit neuf jamais vendu, pour le compteur « Nouveaux ».
    await apiPost(request, token, '/pwa/products', {
      name: `LotG neuf ${uid()}`, unit: 'unité', price: 500, purchase_price: 200, threshold: 0, stock: 3,
    });

    // 6 ventes (plancher de vitesse 7 j) : couverture ~2 j, produit « À traiter ».
    await sell(request, token, p.id, 6, 2000);
    const cancelled = await sell(request, token, p.id, 1, 2000);
    const r = await request.post(`/pwa/sales/${cancelled.id}/cancel`, {
      headers: auth(token), data: { reason: 'Erreur de saisie (recette lot G)' },
    });
    expect(r.ok(), await r.text()).toBeTruthy();

    const intel = await apiGet(request, token, '/pwa/stock/intelligence');
    const item = (intel.items as any[]).find((i) => i.product_id === p.id);
    expect(item.stock).toBe(2);
    expect(item.status).toBe('replenish');
    expect(item.recommended_quantity).toBeGreaterThan(0);
    expect(item.traffic_light).not.toBe('green');
    expect(intel.summary.new).toBeGreaterThan(0);

    const s360 = await apiGet(request, token, '/pwa/stock/360');
    const line = (s360.items as any[]).find((i) => i.product_id === p.id);
    expect(line.sale_cancellations).toBe(1);
    expect(line.traffic_light).toBe(item.traffic_light);

    await login(page);
    await page.setViewportSize({ width: 430, height: 1400 });
    await openTab(page, 'dashboard');
    await page.locator('#statLowStockCard').click();
    await expect(page.locator('#stockIntelligence')).toBeVisible();
    await expect(page.locator('#stockIntelligenceNew')).toHaveText(String(intel.summary.new));

    // Carte du produit (filtre « À traiter ») : pastille = feu de l'API, et
    // une quantité conseillée n'est jamais affichée avec un feu vert.
    const card = page.locator('.stock-v2-product', { hasText: name });
    await expect(card).toBeVisible();
    await expect(card.locator('.stock-light')).toHaveAttribute('data-traffic-light', item.traffic_light);
    await expect(card).toContainText(`Commander ${item.recommended_quantity}`);
    for (const c of await page.locator('.stock-v2-product').all()) {
      if ((await c.locator('.stock-v2-action').count()) > 0) {
        await expect(c.locator('.stock-light')).not.toHaveAttribute('data-traffic-light', 'green');
      }
    }

    // Filtre « Nouveaux ».
    await page.locator('[data-stock-filter="new"]').click();
    await expect(page.locator('.stock-v2-product').first()).toContainText('Nouveau');

    // Détail 360 : annulation de vente visible sur la ligne du produit.
    const toggle = page.locator('#stock360Toggle');
    if (await toggle.isVisible()) await toggle.click();
    const row = page.locator('#stock360Body tr', { hasText: name });
    await expect(row.locator('[data-cancel="sale"]')).toContainText('1 vente annulée');

    await page.locator('[data-stock-filter="replenish"]').click();
    await page.locator('#stockIntelligence').screenshot({ path: '/tmp/out/lot-g-stock.png' });
  });
});

test.describe('Dépenses : échec de l’analyse financière', () => {
  test('message d’erreur clair et bouton Réessayer', async ({ page }) => {
    let fail = true;
    await page.route('**/pwa/finance/overview**', (route) =>
      fail
        ? route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Erreur serveur simulée' }) })
        : route.continue());
    await login(page);
    await openMore(page, 'expenses');
    const error = page.locator('#expensesLoadError');
    await expect(error).toBeVisible();
    await expect(error).toContainText('Impossible de charger les dépenses');
    await expect(page.locator('#expensesList')).not.toContainText('Chargement des dépenses de la période');
    await page.screenshot({ path: '/tmp/out/lot-g-depenses-erreur.png' });

    fail = false;
    await page.locator('#expensesRetry').click();
    await expect(error).toBeHidden();
    await expect(page.locator('#expensesList')).not.toContainText('Chargement des dépenses de la période', { timeout: 10_000 });
  });
});
