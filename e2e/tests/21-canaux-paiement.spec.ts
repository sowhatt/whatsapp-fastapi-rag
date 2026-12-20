import { test, expect, login, uid, apiToken, apiGet, apiPost } from './helpers';

// R1 « Moyens de paiement unifiés » : référentiel unique côté serveur et PWA.
const LIBELLES = ['Espèces', 'Mobile Money', 'Carte', 'Virement / banque'];
const CODES = ['cash', 'mobile_money', 'card', 'bank_transfer'];
const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

async function produit(request: any, token: string) {
  return apiPost(request, token, '/pwa/products', { name: `Canal ${uid()}`, unit: 'unité', price: 1000, purchase_price: 600, threshold: 0, stock: 50 });
}

function venteBody(productId: number, extra: Record<string, unknown> = {}) {
  return {
    occurred_at: new Date().toISOString(), customer_id: null, items: [{ product_id: productId, quantity: 1 }],
    paid_amount: 1000, payment_channel: 'cash', due_date: null, offline_sale_id: crypto.randomUUID(), ...extra,
  };
}

test.describe('Moyens de paiement unifiés', () => {
  test('API : canal inconnu refusé (vente, encaissement, achat, dépense)', async ({ request }) => {
    const token = await apiToken(request);
    const p = await produit(request, token);

    const vente = await request.post('/pwa/sales', { headers: auth(token), data: venteBody(p.id, { payment_channel: 'n_importe_quoi' }) });
    expect(vente.status()).toBe(422);
    expect(await vente.text()).toContain('Moyen de paiement inconnu');

    const client = await apiPost(request, token, '/pwa/customers', { name: `Client canal ${uid()}`, phone: '22961111111' });
    const credit = await apiPost(request, token, '/pwa/sales', venteBody(p.id, { paid_amount: 0, customer_id: client.id, due_date: new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10) }));
    const enc = await request.post('/pwa/payments', { headers: auth(token), data: { sale_id: credit.id, amount: 500, channel: 'n_importe_quoi' } });
    expect(enc.status()).toBe(422);

    const achat = await request.post('/pwa/v2/purchases', {
      headers: auth(token),
      data: { idempotency_key: `canal-${uid()}-${uid()}`, supplier_id: null, items: [{ product_id: p.id, quantity: 1, unit_cost: 600 }],
        paid_amount: 600, payment_channel: 'n_importe_quoi', due_date: null, original_currency: 'XOF', exchange_rate: null },
    });
    expect(achat.status()).toBe(422);

    const dep = await request.post('/pwa/expenses', { headers: auth(token), data: { entry_type: 'expense', amount: 100, channel: 'n_importe_quoi', label: `Dép ${uid()}`, category: 'autre' } });
    expect(dep.status()).toBe(422);
  });

  test('API : alias mtn_momo accepté et enregistré comme mobile_money', async ({ request }) => {
    const token = await apiToken(request);
    const p = await produit(request, token);
    const sale = await apiPost(request, token, '/pwa/sales', venteBody(p.id, { payment_channel: 'mtn_momo' }));
    const payments = await apiGet(request, token, `/pwa/sales/${sale.id}/payments`) as any[];
    expect(payments.map((x) => x.channel)).toEqual(['mobile_money']);

    const dep = await apiPost(request, token, '/pwa/expenses', { entry_type: 'expense', amount: 300, channel: 'mtn_momo', label: `Taxi ${uid()}`, category: 'transport' });
    expect(dep.channel).toBe('mobile_money');
  });

  test('écran : toutes les listes de canaux proposent les mêmes libellés', async ({ page }) => {
    await login(page);
    for (const id of ['saleChannel', 'expressDepositChannel', 'receivablePaymentChannel', 'purchasePaymentChannel', 'supplierPaymentChannel', 'expenseChannel', 'refundChannel']) {
      const options = await page.locator(`#${id} option`).evaluateAll((els) =>
        els.filter((o) => (o as HTMLOptionElement).value).map((o) => [(o as HTMLOptionElement).value, (o.textContent || '').trim()]));
      expect(options.map((o) => o[1]), id).toEqual(LIBELLES);
      expect(options.map((o) => o[0]), id).toEqual(CODES);
    }
  });
});
