import { test, expect, uid, apiToken, apiPost } from './helpers';

// Export comptable : la période et les dates suivent le fuseau de la boutique
// (Africa/Porto-Novo, UTC+1), comme le CA de l'accueil.
const parseCsv = (text: string) => {
  const lines = text.replace(/^﻿/, '').trim().split('\r\n');
  const headers = lines[0].split(';');
  return lines.slice(1).map((l) => Object.fromEntries(l.split(';').map((v, i) => [headers[i], v])));
};
const beninDay = (d: Date) => new Date(d.getTime() + 3600_000).toISOString().slice(0, 10);

test.describe('Export comptable : fuseau de la boutique', () => {
  test('une vente à 23 h 30 heure du Bénin reste dans l’export de la veille', async ({ request }) => {
    const token = await apiToken(request);
    const p = await apiPost(request, token, '/pwa/products', { name: `Export ${uid()}`, unit: 'unité', price: 2000, purchase_price: 800, threshold: 0, stock: 20 });
    const now = new Date();
    // Veille (heure du Bénin) à 23 h 30 = 22 h 30 UTC
    const today = beninDay(now);
    const [y, m, d] = today.split('-').map(Number);
    const occurred = new Date(Date.UTC(y, m - 1, d - 1, 22, 30));
    const day = beninDay(occurred);
    const sale = await apiPost(request, token, '/pwa/sales', {
      occurred_at: occurred.toISOString(), customer_id: null, items: [{ product_id: p.id, quantity: 1 }],
      paid_amount: 2000, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(),
    });
    const saleId = sale.id ?? sale.sale_id ?? sale.sale?.id;
    expect(saleId, JSON.stringify(sale)).toBeTruthy();

    const get = async (since: string, until: string) => {
      const r = await request.get(`/pwa/exports/sales.csv?mode=summary&since=${since}&until=${until}`, { headers: { Authorization: `Bearer ${token}` } });
      expect(r.status()).toBe(200);
      return parseCsv(await r.text());
    };

    const rows = await get(day, day);
    const row = rows.find((r) => r.operation_id === String(saleId));
    expect(row, 'vente présente dans l’export de la veille').toBeTruthy();
    expect(row!.date_locale).toBe(`${day} 23:30`);
    expect(row!.date_utc.startsWith(`${day}T22:30`)).toBeTruthy();
    expect(row!.fuseau).toBe('Africa/Porto-Novo');
    expect(row!.statut).toBe('paid');
    expect(row!.statut_libelle).toBe('payée');

    // Absente de l’export du jour suivant (heure du Bénin)
    const next = beninDay(new Date(occurred.getTime() + 3600_000 * 2));
    const after = await get(next, next);
    expect(after.find((r) => r.operation_id === String(saleId))).toBeFalsy();
  });
});
