import { test, expect, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Lot B : achats cohérents, coût moyen pondéré, stock intelligent et parité CFA. */

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

async function newProduct(request: APIRequestContext, token: string, extra: Record<string, unknown> = {}) {
  const name = `LotB ${uid()}`;
  return apiPost(request, token, '/pwa/products', {
    name, unit: 'unité', price: 2000, purchase_price: 1000, threshold: 0, stock: 10, ...extra,
  });
}

function purchaseBody(items: unknown[], extra: Record<string, unknown> = {}) {
  return {
    idempotency_key: `lotb-${uid()}-${uid()}`,
    supplier_id: null,
    items,
    paid_amount: 0,
    payment_channel: 'cash',
    due_date: null,
    original_currency: 'XOF',
    exchange_rate: null,
    ...extra,
  };
}

function isoDay(offsetDays: number) {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return d.toISOString().slice(0, 10);
}

test.describe('Achats : montants cohérents', () => {
  test('un total de ligne incohérent est refusé (10 × 9 000 ≠ 1 000)', async ({ request }) => {
    const token = await apiToken(request);
    const p = await newProduct(request, token);
    const r = await request.post('/pwa/v2/purchases', {
      headers: auth(token),
      data: purchaseBody([{ product_id: p.id, quantity: 10, unit_cost: 9000, line_total: 1000 }], { paid_amount: 1000 }),
    });
    expect(r.status()).toBe(400);
    expect((await findProduct(request, token, p.name)).stock).toBe(10);
  });

  test('une échéance dans le passé est refusée pour un achat à crédit', async ({ request }) => {
    const token = await apiToken(request);
    const p = await newProduct(request, token);
    const supplier = await apiPost(request, token, '/pwa/suppliers', { name: `Fourn LotB ${uid()}`, phone: '22967000001' });
    const r = await request.post('/pwa/v2/purchases', {
      headers: auth(token),
      data: purchaseBody([{ product_id: p.id, quantity: 1, unit_cost: 1000 }],
        { supplier_id: supplier.id, due_date: isoDay(-3) }),
    });
    expect(r.status()).toBe(400);
    expect(await r.text()).toContain('passé');
  });

  test('coût moyen pondéré : stock 10 à 1 000 + 10 à 1 500 → 1 250', async ({ request }) => {
    const token = await apiToken(request);
    const p = await newProduct(request, token);
    await apiPost(request, token, '/pwa/v2/purchases',
      purchaseBody([{ product_id: p.id, quantity: 10, unit_cost: 1500 }], { paid_amount: 15000 }));
    const after = await findProduct(request, token, p.name);
    expect(after.stock).toBe(20);
    expect(after.purchase_price).toBe(1250);
  });
});

test.describe('Stock intelligent : lecture à jour', () => {
  test('produit créé puis vendu : présent tout de suite, feu non vert si commande conseillée', async ({ request }) => {
    const token = await apiToken(request);
    const p = await newProduct(request, token, { stock: 6, threshold: 1 });
    await apiPost(request, token, '/pwa/sales', {
      occurred_at: new Date().toISOString(),
      customer_id: null,
      items: [{ product_id: p.id, quantity: 4 }],
      paid_amount: 8000,
      payment_channel: 'cash',
      due_date: null,
      offline_sale_id: crypto.randomUUID(),
    });
    const intel = await apiGet(request, token, '/pwa/stock/intelligence');
    const item = (intel.items as any[]).find((i) => i.product_id === p.id);
    expect(item, 'produit absent de /pwa/stock/intelligence').toBeTruthy();
    expect(item.stock).toBe(2);
    expect(item.sold_30d).toBe(4);
    // Vendu il y a moins d'un jour : vitesse calculée sur 7 jours minimum, pas 30
    // (une seule journée donnerait une commande conseillée démesurée).
    expect(item.velocity_30d).toBeCloseTo(4 / 7, 2);
    expect(item.recommended_quantity).toBeGreaterThan(0);
    expect(item.traffic_light).not.toBe('green');

    const s360 = await apiGet(request, token, '/pwa/stock/360');
    const line = (s360.items as any[]).find((i) => i.product_id === p.id);
    expect(line.recommended_quantity).toBeGreaterThan(0);
    expect(line.traffic_light).not.toBe('green');
  });

  test('produit neuf jamais vendu : statut « new », pas « dormant »', async ({ request }) => {
    const token = await apiToken(request);
    const p = await newProduct(request, token, { stock: 5 });
    const intel = await apiGet(request, token, '/pwa/stock/intelligence');
    const item = (intel.items as any[]).find((i) => i.product_id === p.id);
    expect(item.status).toBe('new');
  });
});

test.describe('Devises : parité fixe du franc CFA', () => {
  test('1 EUR = 655,957 XOF sans appel réseau', async ({ request }) => {
    const token = await apiToken(request);
    const r = await apiPost(request, token, '/pwa/currencies/convert',
      { amount: '100', from_currency: 'EUR', to_currency: 'XOF' });
    expect(Number(r.rate)).toBe(655.957);
    expect(r.converted_amount).toBe('65596');
  });
});
