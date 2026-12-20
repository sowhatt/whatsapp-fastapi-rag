import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet, SELLER } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Relance manuelle WhatsApp des créances. */

async function creditSale(request: APIRequestContext, token: string, client: string, phone: string) {
  const product = await apiPost(request, token, '/pwa/products', {
    name: `Relance ${uid()}`, unit: 'unité', price: 12500, purchase_price: 8000, threshold: 0, stock: 5,
  });
  const customer = await apiPost(request, token, '/pwa/customers', { name: client, phone });
  const due = new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10);
  const sale = await apiPost(request, token, '/pwa/sales', {
    occurred_at: new Date().toISOString(), customer_id: customer.id,
    items: [{ product_id: product.id, quantity: 1 }], paid_amount: 2500, payment_channel: 'cash',
    due_date: due, offline_sale_id: crypto.randomUUID(),
  });
  return { sale, customer };
}

test.describe('Relance WhatsApp des créances', () => {
  test('API : message prêt, numéro international, relance comptée', async ({ request }) => {
    const token = await apiToken(request);
    const client = `Awa ${uid()}`;
    const { sale } = await creditSale(request, token, client, '0197123456');

    const r1 = await apiPost(request, token, `/pwa/sales/${sale.id}/reminder`, {});
    expect(r1.phone).toBe('2290197123456');
    expect(r1.message).toContain(`Bonjour ${client}`);
    expect(r1.message).toContain('10');
    expect(r1.message).toContain('000 FCFA');
    expect(r1.message).toContain('votre achat du ');
    expect(r1.message).not.toContain('n°');
    expect(r1.whatsapp_url).toMatch(/^https:\/\/wa\.me\/2290197123456\?text=/);
    expect(r1.reminder_count).toBe(1);
    expect(r1.previous_reminder_at).toBeNull();

    const r2 = await apiPost(request, token, `/pwa/sales/${sale.id}/reminder`, {});
    expect(r2.reminder_count).toBe(2);
    expect(r2.previous_reminder_at).toBeTruthy();

    const sales = await apiGet(request, token, '/pwa/sales');
    const row = (sales as any[]).find((s) => s.id === sale.id);
    expect(row.reminder_count).toBe(2);
    expect(row.last_reminder_at).toBeTruthy();
  });

  test('API : vente soldée refusée ; le vendeur peut relancer', async ({ request }) => {
    const token = await apiToken(request);
    const product = await apiPost(request, token, '/pwa/products', {
      name: `Soldé ${uid()}`, unit: 'unité', price: 1000, purchase_price: 500, threshold: 0, stock: 5,
    });
    const paid = await apiPost(request, token, '/pwa/sales', {
      occurred_at: new Date().toISOString(), customer_id: null, items: [{ product_id: product.id, quantity: 1 }],
      paid_amount: 1000, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(),
    });
    const refused = await request.post(`/pwa/sales/${paid.id}/reminder`, { headers: { Authorization: `Bearer ${token}` } });
    expect(refused.status()).toBe(400);

    const { sale } = await creditSale(request, token, `Koffi ${uid()}`, '97000000');
    const seller = await apiToken(request, SELLER);
    const ok = await request.post(`/pwa/sales/${sale.id}/reminder`, { headers: { Authorization: `Bearer ${seller}` } });
    expect(ok.ok(), await ok.text()).toBeTruthy();
  });

  test('PWA : le bouton ouvre WhatsApp et affiche « Relancé aujourd’hui »', async ({ page, request }) => {
    const token = await apiToken(request);
    const client = `Débiteur relance ${uid()}`;
    await creditSale(request, token, client, '22966112233');

    // Ne jamais quitter la recette vers WhatsApp : on capte l'URL ouverte.
    await page.addInitScript(() => {
      (window as any).__opened = [];
      window.open = ((url: string) => { (window as any).__opened.push(url); return {} as Window; }) as any;
    });
    await login(page);
    await openMore(page, 'customers');
    const row = page.locator('#receivableList article', { hasText: client });
    await expect(row).toContainText('Jamais relancé');
    await row.locator('[data-receivable-remind]').click();
    await expect.poll(() => page.evaluate(() => (window as any).__opened[0] || '')).toMatch(/^https:\/\/wa\.me\/22966112233\?text=Bonjour/);
    await expect(page.locator('#receivableList article', { hasText: client })).toContainText('Relancé aujourd’hui');

    // Seconde relance dans les 24 h : confirmation demandée.
    let asked = '';
    page.once('dialog', (d) => { asked = d.message(); d.dismiss(); });
    await page.locator('#receivableList article', { hasText: client }).locator('[data-receivable-remind]').click();
    await expect.poll(() => asked).toContain('moins de 24 h');
  });
});
