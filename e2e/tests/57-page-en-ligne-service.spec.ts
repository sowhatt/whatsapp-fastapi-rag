import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

/** Comme 54 : demande Shop et Online ensemble (RECETTE_ONLINE=1), sur une base où la boutique en ligne n'existe pas encore. */
test.skip(!process.env.RECETTE_ONLINE, 'Service Whatzabi Online non démarré');
test.use({ viewport: { width: 390, height: 844 } });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png`, fullPage: true } : {};

test('le salon ouvre sa page, une cliente y réserve, la demande arrive dans l’agenda', async ({ page, request, browser }) => {
  const token = await apiToken(request), id = uid();
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  await request.patch('/pwa/settings/commerce', { headers: { Authorization: `Bearer ${token}` }, data: { business_timezone: cur.business_timezone,
    shop_name: 'Salon Recette', business_type: 'hairdressing', country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  const base = { price_from: false, hour_value: 1000, supplies: [], details: {} };
  await apiPost(request, token, '/pwa/services', { ...base, name: `Tresses ${id}`, price: 15000, duration_minutes: 180, place: 'both' });
  await apiPost(request, token, '/pwa/services', { ...base, name: `Coupe ${id}`, price: 2000, duration_minutes: 30, place: 'shop' });

  await page.goto('/auth/metiers');
  await page.locator('#phone').fill(OWNER.phone);
  await page.locator('#password').fill(OWNER.password);
  await page.locator('#loginForm button[type=submit]').click();
  await page.locator('#quickOnline').click();
  await expect(page.locator('#onlineShopTitle')).toHaveText('Ma page en ligne');
  await expect(page.locator('#onlineShopNewText')).toContainText('créneaux libres');
  await page.screenshot(shot('p1-ouvrir'));
  const [space] = await Promise.all([page.waitForEvent('popup'), page.locator('#onlineShopCreate').click()]);
  await space.waitForURL(/\/merchant$/);
  await expect(page.locator('#onlineShopReady')).toBeVisible();
  await page.screenshot(shot('p2-ouverte'));
  const address = (await page.locator('#onlineShopView').getAttribute('href'))!;

  const phone = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const guest = await phone.newPage();
  const errors: string[] = [];
  guest.on('pageerror', (e) => errors.push(e.message));
  await guest.goto(address);
  await expect(guest.locator('#prestation-choisie option')).toHaveCount(2);
  await expect(guest.locator('#jours input').first()).toBeAttached();
  const pick = guest.locator('#prestation-choisie');
  await pick.selectOption({ index: (await pick.locator('option').allTextContents()).findIndex((t) => t.includes('Tresses')) });
  await expect(guest.locator('#lieux')).toBeVisible();
  await guest.locator('#lieux input[value=home]').check();
  await expect(guest.locator('#adresse')).toBeVisible();
  await pick.selectOption({ index: (await pick.locator('option').allTextContents()).findIndex((t) => t.includes('Coupe')) });
  await expect(guest.locator('#lieux')).toBeHidden();
  await expect(guest.locator('#adresse')).toBeHidden();
  await guest.locator('#jours label').nth(1).click();
  await guest.locator('#creneaux label').first().click();
  await guest.screenshot(shot('p3-page-du-salon'));
  await guest.locator('#rdv-nom').fill(`Afi ${id}`);
  await guest.locator('#rdv-tel').fill('01 97 00 00 00');
  await guest.getByRole('button', { name: 'Envoyer la demande' }).click();
  await expect(guest.locator('.done')).toContainText('Demande envoyée');
  await guest.screenshot(shot('p4-demande'));
  await guest.goto(address);
  await guest.locator('.product-card', { hasText: `Coupe ${id}` }).getByText('Réserver').click();
  await expect(guest.locator('#rdv')).toBeVisible();
  await expect(guest.locator('#jours input').first()).toBeAttached();
  expect(errors).toEqual([]);
  await phone.close();

  await page.locator('.bottom-nav [data-tab=dashboard]').click();
  await expect(page.locator('#servicesRequestList .agenda-item', { hasText: `Afi ${id}` })).toContainText('À confirmer');
});
