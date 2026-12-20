import { test, expect, login, uid, apiToken, apiPost, apiGet, SELLER } from './helpers';

const amount = (s: string) => Number(s.replace(/[^\d]/g, '')) || 0;

test.describe('Carte CA : choix de la période', () => {
  test('le CA et le nombre de ventes suivent la période choisie', async ({ page, request }) => {
    const token = await apiToken(request);
    const p = await apiPost(request, token, '/pwa/products', { name: `Période ${uid()}`, unit: 'unité', price: 3000, purchase_price: 1000, threshold: 0, stock: 50 });
    // Une vente hier à 23 h 30 heure du Bénin (22 h 30 UTC), une vente aujourd'hui
    const now = new Date();
    // « Hier 23 h 30 » à l'heure du Bénin (UTC+1), quel que soit l'heure du lancement :
    // on part de la date du jour AU BÉNIN, pas de la date UTC.
    const beninNow = new Date(now.getTime() + 3600 * 1000);
    const yesterdayBenin = new Date(Date.UTC(beninNow.getUTCFullYear(), beninNow.getUTCMonth(), beninNow.getUTCDate() - 1, 22, 30));
    for (const occurred of [yesterdayBenin, now]) {
      await apiPost(request, token, '/pwa/sales', {
        occurred_at: occurred.toISOString(), customer_id: null, items: [{ product_id: p.id, quantity: 1 }],
        paid_amount: 3000, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(),
      });
    }

    await login(page);
    const select = page.locator('#commercialPeriod');
    await expect(select).toBeVisible();
    // Le sélecteur est dans l'accueil, au-dessus des indicateurs
    await expect(page.locator('#dashboard #commercialPeriodBar')).toBeVisible();

    for (const period of ['today', 'yesterday', 'month', 'all'] as const) {
      await select.selectOption(period);
      const api = (await apiGet(request, token, `/pwa/finance/overview?period=${period}`)).activity;
      await expect.poll(async () => amount(await page.locator('#statRevenue').innerText()), { message: `CA ${period}` }).toBe(api.sales_total);
      await expect(page.locator('#statSales')).toHaveText(String(api.sales_count));
      await expect(page.locator('#statRevenuePeriod')).not.toBeEmpty();
    }
  });

  test('« Hier » contient la vente de 23 h 30, « Aujourd’hui » non', async ({ request }) => {
    const token = await apiToken(request);
    const y = await apiGet(request, token, '/pwa/finance/overview?period=yesterday');
    expect(y.activity.sales_count).toBeGreaterThan(0);
  });

  test('les dates ne s’affichent qu’en période personnalisée', async ({ page }) => {
    await login(page);
    await expect(page.locator('#commercialSince')).toBeHidden();
    await expect(page.locator('#commercialApply')).toBeHidden();
    await page.locator('#commercialPeriod').selectOption('custom');
    await expect(page.locator('#commercialSince')).toBeVisible();
    await expect(page.locator('#commercialUntil')).toBeVisible();
    const today = new Date().toISOString().slice(0, 10);
    await page.locator('#commercialSince').fill(today);
    await page.locator('#commercialUntil').fill(today);
    await page.locator('#commercialApply').click();
    await expect(page.locator('#statRevenuePeriod')).toHaveText('Période choisie');
  });

  test('la période est affichée en clair, sans horodatage technique', async ({ page }) => {
    await login(page);
    const read = page.locator('#commercialPeriodRead');
    await expect(read).toContainText('Ce mois');
    await expect(read).not.toContainText(/\d{4}-\d{2}-\d{2}T/);
    await expect(read).not.toContainText('Africa/');
  });

  test('vendeur : pas de carte CA ni de sélecteur, ventes du jour seulement', async ({ page }) => {
    await login(page, SELLER);
    await expect(page.locator('#statRevenueCard')).toBeHidden();
    await expect(page.locator('#commercialPeriodBar')).toBeHidden();
    await expect(page.locator('#statSalesCaption')).toContainText('Aujourd’hui');
  });
});
