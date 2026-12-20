import { test, expect, uid, apiToken, apiPost, apiGet, SELLER } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Lot A — argent juste côté ventes : dette concurrente (C1), antidatage et prix (M3). */

const H = (t: string) => ({ Authorization: `Bearer ${t}` });
const day = (n: number) => new Date(Date.now() + n * 864e5);

async function setup(request: APIRequestContext, price = 10000, stock = 50) {
  const owner = await apiToken(request);
  const p = await apiPost(request, owner, '/pwa/products', {
    name: `Argent ${uid()}`, unit: 'unité', price, purchase_price: Math.round(price * 0.6), threshold: 0, stock,
  });
  const c = await apiPost(request, owner, '/pwa/customers', {
    name: `Client argent ${uid()}`, phone: `2296${Math.floor(1e6 + Math.random() * 8e6)}`,
  });
  return { owner, p, c };
}

test.describe('Argent juste côté ventes', () => {
  test('10 ventes à crédit simultanées : dette exacte et encaissements possibles', async ({ request }) => {
    const { owner, p, c } = await setup(request);
    const due = day(30).toISOString().slice(0, 10);
    const results = await Promise.all(Array.from({ length: 10 }, () => request.post('/pwa/sales', {
      headers: H(owner),
      data: { customer_id: c.id, items: [{ product_id: p.id, quantity: 1 }], paid_amount: 0, due_date: due },
    })));
    for (const r of results) expect(r.ok(), await r.text()).toBeTruthy();
    const sales = await Promise.all(results.map((r) => r.json()));
    expect(Number((await apiGet(request, owner, `/pwa/customers/${c.id}/debt`)).debt)).toBe(100000);

    for (const s of sales) {
      await apiPost(request, owner, '/pwa/payments', { sale_id: s.id, amount: 10000, channel: 'cash' });
    }
    expect(Number((await apiGet(request, owner, `/pwa/customers/${c.id}/debt`)).debt)).toBe(0);
  });

  test('le vendeur ne peut ni antidater de 10 jours ni changer le prix', async ({ request }) => {
    const { p } = await setup(request);
    const seller = await apiToken(request, SELLER);
    const back = await request.post('/pwa/sales', { headers: H(seller), data: {
      items: [{ product_id: p.id, quantity: 1 }], paid_amount: 10000, occurred_at: day(-10).toISOString() } });
    expect(back.status()).toBe(403);
    expect(await back.text()).toContain('72 heures');

    const price = await request.post('/pwa/sales', { headers: H(seller), data: {
      items: [{ product_id: p.id, quantity: 1, unit_price: 5000 }], paid_amount: 5000 } });
    expect(price.status()).toBe(403);
    expect(await price.text()).toContain('prix catalogue');

    // Vente hors ligne de la veille : toujours acceptée.
    const ok = await request.post('/pwa/sales', { headers: H(seller), data: {
      items: [{ product_id: p.id, quantity: 1 }], paid_amount: 10000, occurred_at: day(-1).toISOString() } });
    expect(ok.ok(), await ok.text()).toBeTruthy();
  });

  test('le propriétaire peut antidater et changer le prix ; rejeu offline ancien accepté', async ({ request }) => {
    const { owner, p } = await setup(request);
    const offline = `off-${uid()}`;
    const payload = { items: [{ product_id: p.id, quantity: 1, unit_price: 9000 }], paid_amount: 9000,
      occurred_at: day(-10).toISOString(), offline_sale_id: offline };
    const sale = await apiPost(request, owner, '/pwa/sales', payload);
    expect(sale.total_amount).toBe(9000);

    // Rejeu par le vendeur du même offline_sale_id > 72 h : la vente existante est renvoyée.
    const seller = await apiToken(request, SELLER);
    const replay = await request.post('/pwa/sales', { headers: H(seller), data: payload });
    expect(replay.ok(), await replay.text()).toBeTruthy();
    expect((await replay.json()).id).toBe(sale.id);
  });
});
