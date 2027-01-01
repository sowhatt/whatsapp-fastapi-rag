import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

/** Comme 57, avec un rangement de photos côté Online (RECETTE_PHOTOS=1). */
test.skip(!process.env.RECETTE_ONLINE || !process.env.RECETTE_PHOTOS, 'Service Whatzabi Online ou rangement de photos absent');
test.use({ viewport: { width: 390, height: 844 } });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png`, fullPage: true } : {};

test('le salon montre un modèle, une cliente le choisit et réserve', async ({ page, request, browser }) => {
  const token = await apiToken(request), id = uid();
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  await request.patch('/pwa/settings/commerce', { headers: { Authorization: `Bearer ${token}` }, data: { business_timezone: cur.business_timezone,
    shop_name: 'Salon Recette', business_type: 'hairdressing', country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  const base = { price_from: false, hour_value: 1000, supplies: [], details: {}, place: 'shop' };
  await apiPost(request, token, '/pwa/services', { ...base, name: `Coupe ${id}`, price: 2000, duration_minutes: 30 });
  await apiPost(request, token, '/pwa/services', { ...base, name: `Tresses ${id}`, price: 15000, duration_minutes: 180 });
  await apiPost(request, token, '/pwa/services', { ...base, name: `Mariage ${id}`, price: 40000, duration_minutes: 240, price_from: true });
  const { login_url: login } = await apiPost(request, token, '/pwa/online-shop/access', { create: true });
  const { public_url: address } = await apiGet(request, token, '/pwa/online-shop');

  await page.goto(login);
  if (!/\/merchant$/.test(page.url())) await page.getByRole('button').first().click();
  await page.waitForURL(/\/merchant$/);
  await page.locator('.bottom-nav').getByText('Modèles').click();
  // La photo de l'essai est fabriquée ici : une image du navigateur, pas une personne.
  const picture = process.env.RECETTE_PHOTO || Buffer.from((await page.evaluate(() => {
    const c = document.createElement('canvas'); c.width = 800; c.height = 1000; const g = c.getContext('2d')!;
    g.fillStyle = '#7a4a2a'; g.fillRect(0, 0, 800, 1000); return c.toDataURL('image/jpeg').split(',')[1];
  })), 'base64');
  const add = async (title: string, service: string | null, video = '', photo = true) => {
    await page.getByRole('button', { name: 'Ajouter un modèle' }).click();
    await page.getByLabel('Nom').fill(title);
    if (photo) {
      await page.locator('.file-input').setInputFiles(typeof picture === 'string' ? picture : { name: 'photo.jpg', mimeType: 'image/jpeg', buffer: picture });
      await expect(page.locator('canvas.model-preview')).toBeVisible();
    }
    await expect(page.getByLabel('Nom')).toHaveValue(title);
    if (video) await page.getByLabel(/Lien d’une vidéo/).fill(video);
    if (service) await page.getByLabel('Service à réserver').selectOption({ label: service });
  };
  await add('Nattes collées', `Tresses ${id}`, 'https://www.tiktok.com/@salon/video/7300000000000000000?is_from_webapp=1');
  await page.screenshot(shot('g1-ajouter'));
  await page.getByRole('button', { name: 'Montrer sur ma page' }).click();
  await expect(page.locator('.form-ok')).toHaveText('C’est visible sur votre page.');
  await add('Chignon de mariage', `Mariage ${id}`);
  await page.getByRole('button', { name: 'Montrer sur ma page' }).click();
  await expect(page.locator('.model-grid li')).toHaveCount(2);
  await add('En mouvement', null, 'https://exemple.com/video', false);
  await page.getByRole('button', { name: 'Montrer sur ma page' }).click();
  await expect(page.locator('.form-error')).toContainText('TikTok');
  await page.getByLabel(/Lien d’une vidéo/).fill('https://youtu.be/abcDEF12345');
  await page.getByRole('button', { name: 'Montrer sur ma page' }).click();
  await expect(page.locator('.model-grid li')).toHaveCount(3);
  await page.getByRole('button', { name: 'Mettre Nattes collées en premier' }).click();
  await expect(page.locator('.model-grid li').first()).toContainText('Nattes collées');
  await page.screenshot(shot('g2-mes-modeles'));

  const phone = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const guest = await phone.newPage();
  const errors: string[] = [];
  guest.on('pageerror', (e) => errors.push(e.message));
  await guest.goto(address);
  await expect(guest.locator('.model-strip li')).toHaveCount(3);
  await guest.screenshot(shot('g3-page'));
  await guest.locator('.model-strip [data-zoom]').first().click();
  await expect(guest.locator('#photo-modele')).toBeVisible();
  await guest.locator('#photo-modele').getByText('Fermer').click();
  await expect(guest.locator('#photo-modele')).toHaveCount(0);
  await guest.locator('.model-strip li', { hasText: 'Nattes collées' }).getByText('Je veux ce modèle').click();
  await expect(guest.locator('.model-chosen')).toContainText('Nattes collées');
  expect(await guest.locator('#prestation-choisie option:checked').textContent()).toBe(`Tresses ${id}`);
  await guest.locator('#jours label').nth(2).click();
  await guest.locator('#creneaux label').first().click();
  await guest.screenshot({ ...shot('g4-choisi'), fullPage: false });
  await guest.locator('#rdv-nom').fill(`Afi ${id}`);
  await guest.locator('#rdv-tel').fill('01 97 00 00 00');
  await guest.getByRole('button', { name: 'Envoyer la demande' }).click();
  await expect(guest.locator('.done')).toContainText('modèle « Nattes collées »');

  // Prix « à partir de » : le modèle ouvre la demande de devis de son service.
  await guest.goto(address);
  await guest.locator('.model-strip li', { hasText: 'Chignon de mariage' }).getByText('Je veux ce modèle').click();
  await expect(guest.locator('#devis')).toBeVisible();
  await expect(guest.locator('#devis .model-chosen')).toContainText('Chignon de mariage');
  await guest.screenshot(shot('g5-devis'));
  await guest.locator('#devis-nom').fill(`Bola ${id}`);
  await guest.locator('#devis-tel').fill('01 96 00 00 00');
  await guest.locator('#devis').getByRole('button', { name: 'Envoyer la demande' }).click();
  await expect(guest.locator('.done')).toContainText('Demande de devis envoyée');
  expect(errors).toEqual([]);
  await phone.close();

  await page.goto('/auth/metiers');
  await page.locator('#phone').fill(OWNER.phone);
  await page.locator('#password').fill(OWNER.password);
  await page.locator('#loginForm button[type=submit]').click();
  await expect(page.locator('#servicesRequestList .agenda-item', { hasText: `Afi ${id}` })).toContainText('Modèle choisi : « Nattes collées »');
});
