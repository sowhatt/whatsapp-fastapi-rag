import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

/** Mesures dictées, position de l'atelier, photo d'un service. Demande Shop et Online ensemble (RECETTE_ONLINE=1). */
test.skip(!process.env.RECETTE_ONLINE, 'Service Whatzabi Online non démarré');
test.use({ viewport: { width: 390, height: 844 }, locale: 'fr-FR', geolocation: { latitude: 6.36543, longitude: 2.41833, accuracy: 8 }, permissions: ['geolocation'] });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

test('le tailleur dicte les mesures, montre où il est, et met une photo à son service', async ({ page, request, browser }) => {
  const token = await apiToken(request), id = uid(), headers = { Authorization: `Bearer ${token}` };
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const setTrade = (business_type: string) => request.patch('/pwa/settings/commerce', { headers, data: { business_timezone: cur.business_timezone,
    shop_name: cur.shop_name, business_type, country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  await setTrade('tailoring');
  try {
    const service = await apiPost(request, token, '/pwa/services', { price_from: true, hour_value: 1000, supplies: [], details: {}, place: 'shop', name: `Robe ${id}`, price: 20000, duration_minutes: 240 });
    await apiPost(request, token, '/pwa/online-shop/access', { create: true });
    // Micro du navigateur imité : il « entend » deux phrases, puis se tait.
    await page.addInitScript(() => {
      (window as any).webkitSpeechRecognition = (window as any).SpeechRecognition = class {
        [k: string]: any;
        start() { setTimeout(() => { this.onstart?.(); this.onresult?.({ results: [[{ transcript: 'poitrine 98 taille quatre-vingt-deux et demi' }], [{ transcript: 'hanches 104' }]] }); this.onend?.(); }, 50); }
        stop() { this.onend?.(); } abort() { this.onend?.(); }
      };
    });
    await page.goto('/auth/metiers');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();
    for (const quick of ['#quickCatalog', '#quickAddPurchase', '#quickAddExpense', '#quickScanner']) await expect(page.locator(quick)).toBeVisible();
    await page.locator('#quickAddSale').scrollIntoViewIfNeeded();
    await page.screenshot(shot('m0-actions'));

    // Position : prise sur place, puis montrée parce que le tailleur coche la case.
    await page.locator('.bottom-nav, nav').getByText('Plus', { exact: true }).last().click();
    await page.locator('#moreLocation').click();
    const box = page.locator('dialog.desk-dialog');
    await expect(box.locator('[name=is_public]')).not.toBeChecked();
    await box.locator('[data-locate]').click();
    await expect(box.locator('[data-place]')).toContainText('8 mètres');
    await box.locator('[name=landmark]').fill('En face de la pharmacie');
    await box.locator('[name=is_public]').check();
    await page.screenshot(shot('m1-position'));
    await box.locator('[type=submit]').click();
    await expect(page.locator('#moreLocationInfo')).toHaveText('Visible par vos clients');

    // Mesures dictées, relues avant d'enregistrer.
    await page.locator('#moreQuotes').click();
    await page.locator('#quoteOrder').click();
    await box.locator('[name=customer_name]').fill(`Afi ${id}`);
    await box.locator('[name=customer_phone]').fill('0196000000');
    await box.locator('[data-trade-field=garment]').fill('Robe');
    await box.locator('[data-voice-start]').click();
    await expect(box.locator('[data-trade-field=chest]')).toHaveValue('98');
    await expect(box.locator('[data-trade-field=waist]')).toHaveValue('82.5');
    await expect(box.locator('[data-trade-field=hips]')).toHaveValue('104');
    await box.locator('[data-voice-text]').fill('poitrine 99, taille quatre-vingt-deux et demi, hanches 104, 60');
    await expect(box.locator('[data-trade-field=chest]')).toHaveValue('99');
    await expect(box.locator('[data-voice-result]')).toContainText('Pas compris : 60');
    await box.locator('[data-voice-start]').scrollIntoViewIfNeeded();
    await page.screenshot(shot('m2-mesures'));
    await box.locator('[data-trade-field=delivery_date]').fill('2030-01-10');
    await box.locator('[data-k=label]').fill('Robe');
    await box.locator('[data-k=unit_price]').fill('20000');
    await box.locator('button[type=submit]').click();
    await expect(box.locator('[data-voice-start]')).toBeVisible(); // pas relu : rien n'est parti
    await box.locator('[data-voice-check] input').check();
    await box.locator('button[type=submit]').click();
    const tell = box.locator('[data-tell]');
    await expect(tell).toBeVisible();
    const link = new URL((await tell.getAttribute('href'))!).searchParams.get('text')!.match(/https?:\/\/\S+/)![0];
    await box.locator('[data-dialog-close]').click();

    const client = await (await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' })).newPage();
    await client.goto(link);
    await expect(client.locator('a.go')).toHaveAttribute('href', /destination=6\.365430,2\.418330/);
    await expect(client.locator('body')).toContainText('En face de la pharmacie');
    await client.screenshot(shot('m3-suivi'));
    const { public_url: address } = await apiGet(request, token, '/pwa/online-shop');
    await client.goto(address);
    await expect(client.locator('.practical a.way')).toHaveAttribute('href', /destination=6\.365430,2\.418330/);
    await client.locator('.practical').scrollIntoViewIfNeeded();
    await client.screenshot(shot('m4-page'));
    await client.context().close();

    // Photo du service : la fiche s'ouvre directement dans l'espace en ligne.
    await page.locator('.bottom-nav, nav').getByText('Accueil', { exact: true }).last().click();
    await page.locator('#quickCatalog').click();
    const [space] = await Promise.all([page.waitForEvent('popup'), page.locator(`[data-photo-of="${service.id}"]`).click()]);
    await space.waitForURL(new RegExp(`/merchant/catalog\\?product=${service.id}$`));
    await expect(space.locator('.catalog-row.asked')).toContainText(`Robe ${id}`);
    await expect(space.locator('.catalog-row.asked')).toContainText('Ajouter une photo');
    await space.screenshot(shot('m5-photo'));
  } finally { await setTrade(cur.business_type); }
});
