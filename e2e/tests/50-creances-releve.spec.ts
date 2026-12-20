import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet, SELLER } from './helpers';
import type { APIRequestContext } from '@playwright/test';

/** Patch 0052 : alerte des retards, lignes de créance lisibles, relevé client, écran de caisse. */

const iso = (days: number) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);

async function overdueCustomer(request: APIRequestContext, token: string) {
  const productName = `Pagne relevé ${uid()}`;
  const product = await apiPost(request, token, '/pwa/products', {
    name: productName, unit: 'unité', price: 12000, purchase_price: 7000, threshold: 0, stock: 50,
  });
  const name = `Awa relevé ${uid()}`;
  const phone = `2296${Math.floor(1e6 + Math.random() * 8e6)}`;
  const customer = await apiPost(request, token, '/pwa/customers', { name, phone });
  const sale = await apiPost(request, token, '/pwa/sales', {
    occurred_at: new Date(Date.now() - 20 * 864e5).toISOString(), customer_id: customer.id,
    items: [{ product_id: product.id, quantity: 3 }], paid_amount: 10000, payment_channel: 'mobile_money',
    payment_reference: `REF${uid()}`, due_date: iso(-5), offline_sale_id: crypto.randomUUID(),
  });
  return { productName, name, phone, customer, sale };
}

test.describe('Créances : alerte, lignes lisibles, relevé client', () => {
  test('API : relevé du client avec produits et paiements ; 404 si inconnu ; vendeur autorisé', async ({ request }) => {
    const token = await apiToken(request);
    const { customer, productName, sale } = await overdueCustomer(request, token);

    const statement = await apiGet(request, token, `/pwa/customers/${customer.id}/statement`);
    expect(statement.customer.name).toBe(customer.name);
    expect(statement.totals).toEqual({ sold: 36000, paid: 10000, remaining: 26000 });
    expect(statement.sales).toHaveLength(1);
    expect(statement.sales[0].items_summary).toBe(`3 × ${productName}`);
    expect(statement.sales[0].payments[0]).toMatchObject({ amount: 10000, channel: 'mobile_money' });

    const details = await apiGet(request, token, '/pwa/receivables/details') as any[];
    expect(details.find((d) => d.sale_id === sale.id)?.items_summary).toBe(`3 × ${productName}`);

    const missing = await request.get('/pwa/customers/99999999/statement', { headers: { Authorization: `Bearer ${token}` } });
    expect(missing.status()).toBe(404);

    const seller = await apiToken(request, SELLER);
    const ok = await request.get(`/pwa/customers/${customer.id}/statement`, { headers: { Authorization: `Bearer ${seller}` } });
    expect(ok.ok(), await ok.text()).toBeTruthy();
  });

  test('Accueil : bandeau des retards cliquable vers les créances', async ({ page, request }) => {
    const token = await apiToken(request);
    await overdueCustomer(request, token);
    await login(page);
    const alert = page.locator('#homeOverdueAlert');
    await expect(alert).toBeVisible();
    await expect(alert).toContainText('en retard de paiement');
    await expect(alert).toContainText('à récupérer');
    // Visible sans défilement : dans le premier écran d'un téléphone.
    const box = await alert.boundingBox();
    expect(box!.y + box!.height).toBeLessThan(page.viewportSize()!.height);
    await alert.click();
    await expect(page.locator('#customers')).toBeVisible();
  });

  test('créance : produits, téléphone, jours de retard ; relevé ouvert depuis le nom', async ({ page, request }) => {
    const token = await apiToken(request);
    const { productName, name, phone } = await overdueCustomer(request, token);
    await login(page);
    await openMore(page, 'customers');

    const row = page.locator('#receivableList article', { hasText: name });
    await expect(row).toContainText(`3 × ${productName}`);
    await expect(row).toContainText(`Tél. ${phone}`);
    await expect(row).toContainText(/En retard de \d+ jours?/);

    await row.locator('[data-customer-statement]').click();
    const sheet = page.locator('#customerStatementSheet');
    await expect(sheet).toBeVisible();
    await expect(page.locator('#statementTitle')).toHaveText(name);
    await expect(page.locator('#statementTotals')).toContainText('Reste à payer');
    await expect(page.locator('#statementBody')).toContainText(`3 × ${productName}`);
    await expect(page.locator('#statementBody')).toContainText('Mobile Money');
    // Pas de débordement horizontal dans la feuille.
    const overflow = await sheet.evaluate((node) => node.scrollWidth - node.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);

    // Enregistrer un paiement depuis le relevé ouvre la feuille de paiement.
    await page.locator('[data-statement-pay]').first().click();
    await expect(sheet).toBeHidden();
    await expect(page.locator('#receivablePaymentSheet')).toBeVisible();
    await page.locator('#receivablePaymentCloseBtn').click();
  });

  test('liste des clients : le nom ouvre le relevé, la croix le ferme', async ({ page, request }) => {
    const token = await apiToken(request);
    const { name } = await overdueCustomer(request, token);
    await login(page);
    await openMore(page, 'customers');
    await page.locator('#customerList [data-customer-statement]', { hasText: name }).click();
    await expect(page.locator('#customerStatementSheet')).toBeVisible();
    await expect(page.locator('#statementTitle')).toHaveText(name);
    await page.locator('#statementClose').click();
    await expect(page.locator('#customerStatementSheet')).toBeHidden();
  });
});

test.describe('Caisse : affichage', () => {
  test('résumé avant le formulaire, lien WhatsApp en bouton, cases à cocher alignées', async ({ page, request }) => {
    const token = await apiToken(request);
    const cur = await apiGet(request, token, '/pwa/cash/current');
    if (cur.session) await apiPost(request, token, '/pwa/cash/close', { counted_cash: cur.session.expected_cash, reason: 'reset 0052' });
    await login(page);
    await openMore(page, 'cash');

    const order = await page.evaluate(() => {
      const a = document.getElementById('cashClosingBox')!;
      const b = document.getElementById('cashClosedBox')!;
      return !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    expect(order, 'le résumé de clôture vient avant « Ouvrir la caisse »').toBe(true);

    const style = await page.locator('#cashClosingLink').evaluate((node) => {
      const css = getComputedStyle(node);
      return { display: css.display, background: css.backgroundColor, decoration: css.textDecorationLine };
    });
    expect(style.display).toBe('block');
    expect(style.background).toBe('rgb(15, 118, 110)');
    expect(style.decoration).toBe('none');

    await expect(page.locator('#cashOwnerBox')).toBeVisible();
    for (const id of ['cashRequiredInput', 'cashAutoSendInput']) {
      const box = await page.locator(`#${id}`).boundingBox();
      expect(box!.width, `case ${id}`).toBeLessThanOrEqual(30);
      expect(box!.height).toBeLessThanOrEqual(30);
    }
  });
});
