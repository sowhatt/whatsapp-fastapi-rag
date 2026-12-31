import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';
import type { APIRequestContext, Page } from '@playwright/test';

const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};
test.describe.configure({ mode: 'serial' });
test.use({ viewport: { width: 390, height: 844 } });

async function setTrade(request: APIRequestContext, token: string, business_type: string) {
  const headers = { Authorization: `Bearer ${token}` };
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const r = await request.patch('/pwa/settings/commerce', { headers, data: {
    business_timezone: cur.business_timezone, shop_name: cur.shop_name || 'Recette', business_type,
    country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  expect(r.ok(), await r.text()).toBeTruthy();
}
async function open(page: Page) {
  await page.goto('/auth/metiers');
  await page.locator('#phone').fill(OWNER.phone);
  await page.locator('#password').fill(OWNER.password);
  await page.locator('#loginForm button[type=submit]').click();
  await expect(page.locator('#appView')).toBeVisible();
}
const nav = (page: Page) => page.locator('.bottom-nav button:visible');

test.describe('Whatzabi Service', () => {
  test.afterAll(async ({ request }) => { await setTrade(request, await apiToken(request), 'general_retail'); });

  test('la journée : gains, rendez-vous, cliente sans rendez-vous jusqu’à la vente', async ({ page, request }) => {
    const token = await apiToken(request), id = uid();
    await setTrade(request, token, 'hairdressing');
    const service = await apiPost(request, token, '/pwa/services', {
      name: `Brushing ${id}`, price: 4000, price_from: false, duration_minutes: 45, hour_value: 1000, place: 'shop', supplies: [], details: {} });
    const now = (await apiGet(request, token, '/pwa/service-desk')).now as string;
    await apiPost(request, token, '/pwa/agenda', { kind: 'Rendez-vous', product_id: service.id, quote_id: null, customer_name: `Awa ${id}`, customer_phone: '01 90 11 22 33',
      starts_at: `${now.slice(0, 10)}T17:30`, duration_minutes: 45, place: 'shop', address: null, notes: '', force: true });

    await page.goto('/auth/metiers');
    await expect(page).toHaveTitle('Whatzabi Service');
    await page.screenshot(shot('s0-connexion'));
    await open(page);
    await expect(page.locator('#dashboard')).toBeVisible();
    await expect(page.locator('#dashboard .home-hero')).toContainText('Bonjour');
    await expect(page.locator('#statRevenue')).toBeVisible();
    await expect(page.locator('#recentActivity')).toBeVisible();
    await expect(nav(page)).toHaveText([/Accueil/, /Caisse/, /./, /Agenda/, /Plus/]);
    const item = page.locator('#servicesList .agenda-item', { hasText: `Awa ${id}` });
    await expect(item).toBeVisible();
    await expect(page.locator('.home-hero p')).toContainText(/Aujourd’hui : .*\d/);
    await page.waitForTimeout(2000); // l'inventaire met le menu à jour après 1,5 s
    await expect(nav(page)).toHaveText([/Accueil/, /Caisse/, /./, /Agenda/, /Plus/]);
    await page.screenshot({ ...shot('s1-accueil'), fullPage: true });

    await page.getByRole('button', { name: 'Cliente sans rendez-vous' }).click();
    await page.waitForTimeout(200);
    await page.screenshot(shot('s2-sans-rendez-vous'));
    const search = page.locator('[data-walk-search]');
    if (await search.count()) await search.fill(id);
    await page.locator('[data-walk]:visible', { hasText: `Brushing ${id}` }).click();
    await expect(page.locator('#sales')).toBeVisible();
    await expect(page.locator('#sales')).toContainText(`Brushing ${id}`);
    await page.screenshot(shot('s3-caisse'));
    const sold = async () => (await apiGet(request, token, '/pwa/finance/overview?period=today')).activity.sales_total as number;
    const before = await sold();
    await page.locator('#expressValidateCart').click();
    await page.locator('#expressCheckout').click();
    await page.getByRole('button', { name: 'Confirmer maintenant' }).click();
    await expect.poll(sold).toBe(before + 4000);
    await page.goto('/auth/metiers');
    await expect.poll(async () => Number((await page.locator('.home-hero p').textContent())!.split(',')[0].replace(/\D/g, ''))).toBe(before + 4000);
  });

  test('confirmer, encaisser et annuler un rendez-vous depuis la journée', async ({ page, request }) => {
    const token = await apiToken(request), id = uid();
    const now = (await apiGet(request, token, '/pwa/service-desk')).now as string;
    for (const who of ['Fatou', 'Mariam']) await apiPost(request, token, '/pwa/agenda', { kind: 'Rendez-vous', product_id: null, quote_id: null,
      customer_name: `${who} ${id}`, customer_phone: null, starts_at: `${now.slice(0, 10)}T11:00`, duration_minutes: 30, place: 'shop', address: null, notes: '', force: true });
    await open(page);
    const of = (who: string) => page.locator('#servicesList .agenda-item', { hasText: `${who} ${id}` });
    await of('Fatou').getByRole('button', { name: 'Terminé' }).click();
    await expect(of('Fatou')).toHaveClass(/done/);
    await of('Mariam').getByRole('button', { name: 'Annuler' }).click();
    await page.locator('.desk-dialog [type=submit]').click();
    await expect(of('Mariam')).toHaveCount(0);
    await page.locator('#quickAppointment').click();
    await expect(page.locator('.desk-dialog [name=date]')).toHaveValue(now.slice(0, 10));
    await page.locator('[data-dialog-close]').click();
    // Devis sans numéro : « Envoyer » existe quand même, et le devis passe à « Envoyé ».
    await page.context().route('https://wa.me/**', (route) => route.fulfill({ body: 'ok' }));
    await page.locator('#quickQuote').click();
    const box = page.locator('.desk-dialog');
    await box.locator('[name=customer_name]').fill(`Rose ${id}`);
    await box.locator('[data-k=label]').fill('Mise en plis');
    await box.locator('[data-k=unit_price]').fill('6000');
    await box.locator('[type=submit]').click();
    const send = box.getByRole('link', { name: 'Envoyer le devis' });
    await expect(send).toHaveAttribute('href', /^https:\/\/wa\.me\/\?text=Bonjour/);
    await send.click();
    await expect(box).toHaveCount(0);
    await expect.poll(async () => (await apiGet(request, token, '/pwa/quotes')).find((q: any) => q.customer_name === `Rose ${id}`)?.status).toBe('sent');
    await page.locator('.bottom-nav [data-tab=more]').click();
    await page.screenshot({ ...shot('s4-plus'), fullPage: true });
    await expect(page.locator('#moreServicesApp')).toBeHidden();
    await page.locator('.bottom-nav [data-tab=dashboard]').click();
    await page.locator('#statAppointmentsCard').click();
    await expect(page.locator('#agenda')).toBeVisible();
  });

  test('s’ouvre sans réseau sur sa propre page', async ({ page, context }) => {
    await open(page);
    await expect(page.locator('#offlineReady')).toContainText('Prêt', { timeout: 15000 });
    await context.setOffline(true);
    await page.goto('/auth/metiers');
    await expect(page.locator('#sales')).toBeVisible({ timeout: 15000 });
    await expect(page).toHaveTitle('Whatzabi Service');
    await expect(page.locator('body')).toHaveAttribute('data-app', 'services');
    expect(await page.locator('.bottom-nav .scanner-nav').evaluate((e) => getComputedStyle(e).backgroundColor)).not.toBe('rgb(15, 118, 110)');
    await page.screenshot(shot('s5-sans-reseau'));
    await context.setOffline(false);
  });

  test('l’application habituelle propose Whatzabi Service aux métiers de service seulement', async ({ page, request }) => {
    const token = await apiToken(request);
    await open(page);
    await page.goto('/auth/app');
    await page.locator('.bottom-nav [data-tab=more]').click();
    await expect(page.locator('#moreServicesApp')).toBeVisible();
    await expect(page.locator('#servicesWalkIn')).toBeHidden();
    await setTrade(request, token, 'grocery');
    await page.goto('/auth/app');
    await expect(page.locator('#dashboard')).toBeVisible();
    await expect(page.locator('#servicesWalkIn')).toBeHidden();
    await page.locator('.bottom-nav [data-tab=more]').click();
    await page.waitForTimeout(500);
    await expect(page.locator('#moreServicesApp')).toBeHidden();
    await expect(page.locator('#navAgendaBtn')).toBeHidden();
    // Une supérette qui ouvre la mauvaise adresse est orientée.
    await page.goto('/auth/metiers');
    await expect(page.locator('#servicesOther')).toBeVisible();
    await expect(page.locator('#servicesWalkIn')).toBeHidden();
    await expect(page.locator('#navAgendaBtn')).toBeHidden();
    await page.screenshot(shot('s6-superette'));
    await page.locator('#servicesTrade').click();
    await expect(page.locator('#settingsBusinessType')).toBeVisible();
  });
});
