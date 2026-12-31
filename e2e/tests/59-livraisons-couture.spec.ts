import { test, expect, uid, OWNER, apiToken, apiGet } from './helpers';

test.use({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png`, fullPage: true } : {};
// Le jour de la boutique, pas celui de la machine : ils diffèrent la nuit.
const day = (offset: number) => new Date(Date.now() + offset * 86400000).toLocaleDateString('en-CA', { timeZone: 'Africa/Porto-Novo' });

test('le tailleur suit ses tenues à livrer et le client voit l’avancement', async ({ page, request, browser }) => {
  const token = await apiToken(request), id = uid();
  const auth = { Authorization: `Bearer ${token}` };
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const setTrade = (business_type: string) => request.patch('/pwa/settings/commerce', { headers: auth, data: { business_timezone: cur.business_timezone,
    shop_name: cur.shop_name, business_type, country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  // Chromium sans écran répond toujours « refusé » : on se met dans le cas d'un téléphone jamais interrogé.
  await page.addInitScript(() => Object.defineProperty(Notification, 'permission', { get: () => 'default' }));
  await setTrade('tailoring');
  try {
    const order = async (name: string, garment: string, due: number, stage?: string) => {
      const quote = await (await request.post('/pwa/quotes', { headers: auth, data: { customer_name: `${name} ${id}`, customer_phone: '0197000000',
        details: { garment, delivery_date: day(due) }, items: [{ label: garment, unit_price: 20000 }], deposit_amount: 0 } })).json();
      await request.post(`/pwa/quotes/${quote.id}/status`, { headers: auth, data: { status: 'accepted' } });
      if (stage) await request.post(`/pwa/quotes/${quote.id}/progress`, { headers: auth, data: { stage } });
      return quote;
    };
    await order('Bola', 'Costume', -2, 'doing');
    await order('Chantal', 'Jupe', 1, 'ready');
    await order('Dossou', 'Boubou', 20);

    await page.goto('/auth/metiers');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();
    await expect(page.locator('#servicesDeliveriesTitle')).toHaveText('Tenues à livrer');
    if (process.env.VAPID_PUBLIC_KEY) {
      await expect(page.locator('#servicesAlertOn')).toBeVisible();
      await page.screenshot(shot('l0-alerte'));
      await page.locator('#servicesAlertLater').click();
    }
    const home = page.locator('#servicesDeliveriesList');
    await expect(home.locator('.late', { hasText: `Bola ${id}` })).toContainText('En retard depuis 2 jours');
    await expect(home).toContainText(`Chantal ${id}`);
    await expect(home).not.toContainText(`Dossou ${id}`);

    await page.locator('#servicesDeliveriesAdd').click();
    const form = page.locator('dialog.desk-dialog');
    await form.locator('[name=customer_name]').fill(`Afi ${id}`);
    await form.locator('[name=customer_phone]').fill('0196000000');
    await form.locator('[data-trade-field=garment]').fill('Robe de cérémonie');
    await form.locator('[data-trade-field=delivery_date]').fill(day(3));
    await form.locator('[data-k=label]').fill('Robe sur mesure');
    await form.locator('[data-k=unit_price]').fill('35000');
    await form.locator('[name=deposit]').fill('15000');
    await page.screenshot(shot('l1-commande'));
    await form.locator('[type=submit]').click();
    // L'acompte annoncé s'encaisse dans la foulée ; le reste est attendu pour la livraison.
    await expect(page.locator('dialog.desk-dialog [name=paid]')).toHaveValue('15000');
    await expect(page.locator('dialog.desk-dialog [name=due]')).toHaveValue(day(3));
    await page.locator('dialog.desk-dialog [type=submit]').click();
    await expect(page.locator('dialog.desk-dialog [data-tell]')).toBeVisible();
    await page.locator('dialog.desk-dialog [data-dialog-close]').last().click();
    await expect(page.locator('dialog.desk-dialog')).toHaveCount(0);
    const card = home.locator('.delivery-card', { hasText: `Afi ${id}` });
    await expect(card).toContainText(/Reste à payer : 20.000/);
    await page.screenshot(shot('l2-accueil'));
    await card.getByRole('button', { name: /En couture/ }).click();
    const tell = page.locator('dialog.desk-dialog [data-tell]');
    const url = new URL((await tell.getAttribute('href'))!);
    expect(url.pathname).toBe('/2290196000000');
    const text = url.searchParams.get('text')!;
    expect(text).toContain('votre tenue est en couture');
    await page.screenshot({ ...shot('l3-prevenir'), fullPage: false });
    await page.locator('dialog.desk-dialog [data-dialog-close]').click();
    await expect(card.locator('.badge')).toHaveText('En couture');

    const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' });
    const client = await phone.newPage();
    const errors: string[] = [];
    client.on('pageerror', (e) => errors.push(e.message));
    client.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    await client.goto(text.match(/https?:\/\/\S+/)![0]);
    await expect(client.locator('.steps .now')).toContainText('Votre tenue est en couture.');
    await expect(client.locator('.when')).toContainText('Prévue pour le');
    await client.screenshot(shot('l4-suivi'));
    expect((await client.request.get(`${new URL(client.url()).pathname}/suivi.webmanifest`)).ok()).toBeTruthy();
    expect(errors).toEqual([]);

    await page.locator('#servicesDeliveriesAll').click();
    await expect(page.locator('#quoteList')).toContainText(`Dossou ${id}`);
    const mine = page.locator('#quoteList .delivery-card', { hasText: `Afi ${id}` });
    await mine.getByRole('button', { name: 'Étape et date' }).click();
    await page.locator('dialog.desk-dialog [name=stage]').selectOption('ready');
    await page.locator('dialog.desk-dialog [type=submit]').click();
    await page.locator('dialog.desk-dialog [data-tell]').waitFor();
    await page.locator('dialog.desk-dialog [data-dialog-close]').click();
    await mine.getByRole('button', { name: 'Remise au client' }).click();
    await expect(page.locator('dialog.desk-dialog')).toContainText(/Reste à payer : 20.000/);
    await page.locator('dialog.desk-dialog [data-dialog-close]').click();
    await expect(mine).toHaveCount(0);
    await page.screenshot(shot('l5-toutes'));
    await client.reload();
    await expect(client.locator('.when')).toHaveText('Livrée');
    await phone.close();
  } finally { await setTrade(cur.business_type); }
});
