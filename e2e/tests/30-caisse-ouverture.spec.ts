import { test, expect, apiToken, apiGet, apiPost, uid, SELLER } from './helpers';

/** Ouverture / fermeture de caisse : une caisse par boutique, écart validé par le propriétaire seul. */

const hdr = (t: string) => ({ Authorization: `Bearer ${t}` });

test.describe.configure({ mode: 'serial' });

test('caisse : cycle complet, écart, validation propriétaire, ouverture obligatoire', async ({ request }) => {
  const owner = await apiToken(request);
  const seller = await apiToken(request, SELLER);

  // Repart d'une caisse fermée
  const cur0 = await apiGet(request, owner, '/pwa/cash/current');
  if (cur0.session) await apiPost(request, owner, '/pwa/cash/close', { counted_cash: cur0.session.expected_cash, reason: 'reset test' });

  // Réglage : propriétaire seul
  expect((await request.post('/pwa/cash/settings', { headers: hdr(seller), data: { required: true } })).status()).toBe(403);

  // Ouverture par le vendeur, une seule caisse par boutique
  const opened = await apiPost(request, seller, '/pwa/cash/open', { opening_float: 5000 });
  expect(opened.status).toBe('open');
  expect((await request.post('/pwa/cash/open', { headers: hdr(owner), data: { opening_float: 1 } })).status()).toBe(409);

  // Vente en espèces + dépense en espèces pendant la session
  const name = `Caisse prod ${uid()}`;
  const product = await apiPost(request, owner, '/pwa/products', { name, unit: 'unité', price: 2000, purchase_price: 1000, threshold: 0, stock: 10 });
  await apiPost(request, owner, '/pwa/sales', {
    occurred_at: new Date().toISOString(), items: [{ product_id: product.id, quantity: 2 }],
    paid_amount: 4000, payment_channel: 'cash', offline_sale_id: crypto.randomUUID(),
  });
  const live = await apiGet(request, seller, '/pwa/cash/current');
  expect(live.session.receipts_cash).toBe(4000);
  expect(live.session.expected_cash).toBe(9000);
  expect(live.can_review).toBe(false);

  // Fermeture avec écart sans motif refusée, puis acceptée avec motif
  expect((await request.post('/pwa/cash/close', { headers: hdr(seller), data: { counted_cash: 8500 } })).status()).toBe(422);
  const closed = await apiPost(request, seller, '/pwa/cash/close', { counted_cash: 8500, reason: 'Monnaie rendue en trop' });
  expect(closed.variance).toBe(-500);
  expect(closed.expected_cash).toBe(9000);
  expect(closed.review_status).toBe('pending');

  // Résumé de la journée prêt pour WhatsApp
  const closing = await apiGet(request, seller, `/pwa/cash/${closed.id}/closing`);
  expect(closing.message).toContain('Clôture de caisse');
  expect(closing.message).toContain('Écart : −500');
  expect(closing.message).toContain('Monnaie rendue en trop');
  expect(closing.summary.sales_count).toBeGreaterThanOrEqual(1);
  expect(closing.whatsapp_url).toContain('https://wa.me/');

  // Seul le propriétaire valide
  expect((await request.post(`/pwa/cash/${closed.id}/review`, { headers: hdr(seller), data: {} })).status()).toBe(403);
  const reviewed = await apiPost(request, owner, `/pwa/cash/${closed.id}/review`, { note: 'OK' });
  expect(reviewed.review_status).toBe('approved');
  expect((await request.post(`/pwa/cash/${closed.id}/review`, { headers: hdr(owner), data: {} })).status()).toBe(409);

  // Ouverture obligatoire : vente refusée caisse fermée, acceptée une fois ouverte
  await apiPost(request, owner, '/pwa/cash/settings', { required: true });
  try {
    const blocked = await request.post('/pwa/sales', { headers: hdr(owner), data: {
      occurred_at: new Date().toISOString(), items: [{ product_id: product.id, quantity: 1 }],
      paid_amount: 2000, payment_channel: 'cash', offline_sale_id: crypto.randomUUID() } });
    expect(blocked.status()).toBe(409);
    await apiPost(request, owner, '/pwa/cash/open', { opening_float: 0 });
    await apiPost(request, owner, '/pwa/sales', {
      occurred_at: new Date().toISOString(), items: [{ product_id: product.id, quantity: 1 }],
      paid_amount: 2000, payment_channel: 'cash', offline_sale_id: crypto.randomUUID() });
    const c = await apiGet(request, owner, '/pwa/cash/current');
    await apiPost(request, owner, '/pwa/cash/close', { counted_cash: c.session.expected_cash });
  } finally {
    await apiPost(request, owner, '/pwa/cash/settings', { required: false });
  }
  const hist = await apiGet(request, owner, '/pwa/cash/history');
  expect(hist.length).toBeGreaterThanOrEqual(2);
});

test('caisse : écran — ouvrir, vendre bloqué si obligatoire, fermer avec écart', async ({ page, request }) => {
  const { login, openTab } = await import('./helpers');
  const owner = await apiToken(request);
  const cur = await apiGet(request, owner, '/pwa/cash/current');
  if (cur.session) await apiPost(request, owner, '/pwa/cash/close', { counted_cash: cur.session.expected_cash, reason: 'reset' });
  await apiPost(request, owner, '/pwa/cash/settings', { required: true });
  try {
    await login(page);
    await openTab(page, 'sales');
    await expect(page.locator('#cashBanner')).toBeVisible();
    await expect(page.locator('#cashBannerText')).toContainText('Caisse fermée');
    await page.locator('#cashBannerBtn').click();
    await page.locator('#cashOpenFloat').fill('3000');
    await page.locator('#cashOpenBtn').click();
    await expect(page.locator('#cashOpenBox')).toBeVisible();
    await expect(page.locator('#cashSummary')).toContainText('Espèces attendues');
    await page.locator('#cashCountedInput').fill('2500');
    await expect(page.locator('#cashVarianceLine')).toContainText('Écart');
    await expect(page.locator('#cashReasonWrap')).toBeVisible();
    await page.locator('#cashReasonInput').fill('Erreur de rendu');
    await page.locator('#cashCloseBtn').click();
    await expect(page.locator('#cashClosedBox')).toBeVisible();
    await expect(page.locator('#cashClosingBox')).toBeVisible();
    await expect(page.locator('#cashClosingText')).toContainText('Écart : −500');
    await expect(page.locator('#cashClosingLink')).toHaveAttribute('href', /wa\.me/);
    await expect(page.locator('#cashHistoryList')).toContainText('à valider');
    await page.locator('[data-cash-review]').first().click();
    await expect(page.locator('#cashHistoryList')).toContainText('validé');
  } finally {
    await apiPost(request, owner, '/pwa/cash/settings', { required: false });
  }
});

test('clôture : envoi automatique journalisé, lien modifiable retiré pour le vendeur', async ({ request }) => {
  const owner = await apiToken(request);
  const seller = await apiToken(request, SELLER);
  const cur = await apiGet(request, owner, '/pwa/cash/current');
  if (cur.session) await apiPost(request, owner, '/pwa/cash/close', { counted_cash: cur.session.expected_cash, reason: 'reset' });

  // Réglage réservé au propriétaire
  expect((await request.post('/pwa/cash/settings', { headers: hdr(seller), data: { closing_whatsapp: true } })).status()).toBe(403);
  await apiPost(request, owner, '/pwa/cash/settings', { closing_whatsapp: true });
  try {
    await apiPost(request, seller, '/pwa/cash/open', { opening_float: 1000 });
    const closed = await apiPost(request, seller, '/pwa/cash/close', { counted_cash: 1000 });
    // Pas de configuration Meta en recette : l'envoi est journalisé « non configuré », sans casser la fermeture
    await new Promise((r) => setTimeout(r, 800));
    const asSeller = await apiGet(request, seller, `/pwa/cash/${closed.id}/closing`);
    expect(asSeller.auto_send).toBe(true);
    expect(asSeller.whatsapp_url).toBeNull();            // le vendeur n'a pas de lien modifiable
    expect(asSeller.notification.status).toBe('not_configured');
    expect(asSeller.notification.error).toBeNull();       // détail technique réservé au propriétaire
    const asOwner = await apiGet(request, owner, `/pwa/cash/${closed.id}/closing`);
    expect(asOwner.whatsapp_url).toContain('https://wa.me/');
    expect(asOwner.template_params).toBeUndefined();
    // Renvoi : réservé à ceux qui lisent les rapports
    expect((await request.post(`/pwa/cash/${closed.id}/closing/send`, { headers: hdr(seller), data: {} })).status()).toBe(403);
    expect((await apiPost(request, owner, `/pwa/cash/${closed.id}/closing/send`, {})).queued).toBe(true);
  } finally {
    await apiPost(request, owner, '/pwa/cash/settings', { closing_whatsapp: false });
  }
});
