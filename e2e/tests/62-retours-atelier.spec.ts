import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

test.use({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

/** Retours de Jo, 1er janvier, sur le compte du tailleur. */
test('le tailleur voit ses livraisons d’abord, son métier n’est pas redemandé, un service n’est pas un produit', async ({ page, request }) => {
  const token = await apiToken(request), headers = { Authorization: `Bearer ${token}` }, name = `Robe ${uid()}`;
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const setTrade = (business_type: string) => request.patch('/pwa/settings/commerce', { headers, data: {
    business_timezone: cur.business_timezone, shop_name: cur.shop_name, business_type, country_code: cur.country_code,
    active_shop_address: cur.active_shop_address } });
  expect((await setTrade('tailoring')).ok()).toBeTruthy();
  try {
    await apiPost(request, token, '/pwa/services', { name, price: 20000, price_from: true, duration_minutes: 240, hour_value: 0,
      supplies: [], details: {}, place: 'shop' });
    let onlyServices = true;
    await page.route(/\/pwa\/products(\?|$)/, async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const response = await route.fetch(), all = await response.json();
      await route.fulfill({ response, json: onlyServices ? all.filter((p: any) => p.name === name) : all });
    });
    await page.goto('/auth/metiers');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();

    const top = async (id: string) => (await page.locator(id).boundingBox())!.y;
    await expect(page.locator('#servicesDeliveriesAdd')).toBeVisible();
    expect(await top('#servicesDeliveriesAdd')).toBeLessThan(await top('#servicesWalkIn'));
    // Nouvel appareil : le métier est déjà connu, l'étape est cochée.
    const step = page.locator('[data-onb-step=type]');
    if (await page.locator('#onboardingCard').isVisible()) await expect(step).toHaveClass(/done/);
    await page.screenshot(shot('r1-accueil'));

    const more = () => page.locator('nav').getByText('Plus', { exact: true }).last().click();
    await more();
    await page.locator('#moreProducts').click();
    await expect(page.locator('#productSearchCount')).toHaveText('1 service');
    await expect(page.locator('#barcodeEngineCard')).toBeHidden();
    await expect(page.locator('#criticalStockList')).toBeHidden();
    await expect(page.locator('#serviceForm [name=name]')).toHaveAttribute('placeholder', 'Ex. Robe sur mesure');
    await page.locator('#productSearch').scrollIntoViewIfNeeded();
    await page.screenshot(shot('r2-catalogue'));

    // Le métier change dans les paramètres : la fiche vierge suit.
    await more();
    await page.locator('#moreSettings').click();
    await expect(page.locator('#settingsBusinessType')).toHaveValue('tailoring');
    await expect(page.locator('#settings')).toContainText('profil de votre activité');
    await expect(page.locator('#settingsTradeHelp')).not.toContainText('Ouvrir Whatzabi Service');
    await page.locator('#settingsBusinessType').selectOption('hairdressing');
    await page.locator('#settingsSaveBtn').click();
    await expect(page.locator('#settingsStatus')).toBeHidden();
    await more();
    await page.locator('#moreProducts').click();
    await expect(page.locator('#serviceForm [name=name]')).toHaveAttribute('placeholder', 'Ex. Tresses avec mèches');
    await page.locator('nav').getByText('Accueil', { exact: true }).click();
    await expect(page.locator('#servicesDeliveries')).toBeHidden();
    await expect(page.locator('#servicesWalkIn')).toContainText('Cliente sans rendez-vous');
    await expect(page.locator('#servicesWalkIn')).not.toHaveClass(/second/);

    // Avec des produits, le stock et les codes-barres reviennent.
    onlyServices = false;
    await apiPost(request, token, '/pwa/products', { name: `Fil ${uid()}`, unit: 'pièce', price: 500, purchase_price: 300, stock: 4, threshold: 1 });
    await page.reload();
    await more();
    await page.locator('#moreProducts').click();
    await expect(page.locator('#productSearchCount')).toContainText(/service.*produit/);
    await expect(page.locator('#barcodeEngineCard')).toBeVisible();
  } finally { await setTrade(cur.business_type); }
});

test('une demande pour un autre jour n’est pas rangée dans les rendez-vous du jour, et un stock à 0 n’est pas en rouge', async ({ page }) => {
  await page.route('**/pwa/service-desk', async (route) => {
    const response = await route.fetch(), desk = await response.json();
    await route.fulfill({ response, json: { ...desk, trade: 'hairdressing', is_service_trade: true } });
  });
  const visit = (id: number, customer_name: string, starts_at: string, status: string) => ({ id, customer_name, starts_at, status, kind: 'Rendez-vous',
    product_id: null, service_name: null, duration_minutes: 60, place: 'shop', source: 'online', whatsapp: null });
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Porto-Novo' });
  const asked = visit(2, 'Afi', '2030-01-07T09:00', 'requested');
  await page.route('**/pwa/agenda?*', (route) => route.fulfill({ json: { now: `${today}T08:00`, items: [visit(1, 'Mireille', `${today}T10:00`, 'confirmed')], requests: [asked] } }));
  await page.route('**/pwa/quotes', (route) => route.fulfill({ json: [] }));
  await page.goto('/auth/metiers');
  await page.locator('#phone').fill(OWNER.phone);
  await page.locator('#password').fill(OWNER.password);
  await page.locator('#loginForm button[type=submit]').click();
  await expect(page.locator('#servicesRequests')).toContainText('Afi');
  await expect(page.locator('#servicesRequests')).toContainText('Demandes à confirmer');
  await expect(page.locator('#servicesDay')).toContainText('Mireille');
  await expect(page.locator('#servicesDay')).not.toContainText('Afi');
  await expect(page.locator('#statCashDetail')).not.toContainText('Touche ');
  const stock = page.locator('#statLowStock');
  await expect(stock).toHaveText(/^\d+$/);
  const red = (await page.locator('#statLowStockCard').getAttribute('class'))!.includes('home-stat-alert');
  expect(red).toBe(Number(await stock.textContent()) > 0);
  await page.locator('#servicesRequests').scrollIntoViewIfNeeded();
  await page.screenshot(shot('r3-demandes'));
});
