import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

test.use({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};
const SEWING = /couture|atelier|tissu|tenue|mesure|vêtement|essayage|confection|poitrine|à livrer|nouvelle commande/i;
const HAIR = /coiff|salon|mèche|cheveux/i;

/** Jo, 1er janvier : « même si j'ai choisi coiffure, des écrans de tailleur ». */
test('changer de métier change tous les écrans, dans les deux sens, sans rien effacer', async ({ page, request }) => {
  test.setTimeout(60000);
  page.setDefaultTimeout(8000);
  const token = await apiToken(request), headers = { Authorization: `Bearer ${token}` }, id = uid();
  const robe = `Robe ${id}`, client = `Afi ${id}`;
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const setTrade = (business_type: string) => request.patch('/pwa/settings/commerce', { headers, data: {
    business_timezone: cur.business_timezone, shop_name: cur.shop_name, business_type, country_code: cur.country_code,
    active_shop_address: cur.active_shop_address } });
  expect((await setTrade('tailoring')).ok()).toBeTruthy();
  try {
    const service = await apiPost(request, token, '/pwa/services', { name: robe, price: 20000, price_from: true, duration_minutes: 240,
      hour_value: 0, supplies: [], details: { fabric: 'Au choix', lead_days: 7 }, place: 'shop' });
    const quote = await apiPost(request, token, '/pwa/quotes', { customer_name: client, deposit_amount: 0,
      details: { garment: 'Robe', chest: 98, delivery_date: '2030-01-10' }, items: [{ label: 'Robe', unit_price: 9000 }] });
    await apiPost(request, token, `/pwa/quotes/${quote.id}/status`, { status: 'accepted' });

    await page.goto('/auth/metiers');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();
    const tab = (name: string) => page.locator('nav').getByText(name, { exact: true }).last().click();
    const box = page.locator('dialog.desk-dialog');
    const close = () => box.locator('[data-dialog-close]').click();

    const choose = async (key: string) => {
      await tab('Plus');
      await page.locator('#moreSettings').click();
      await expect(page.locator('#settingsStatus')).toBeHidden();
      await page.locator('#settingsBusinessType').selectOption(key);
      const saved = page.waitForResponse((r) => r.url().includes('/pwa/service-desk') && r.ok());
      await page.locator('#settingsSaveBtn').click();
      await saved;
    };
    /** Chaque écran du métier ; `other` : les mots de l'autre métier, qui ne doivent plus y être. */
    const visit = async (other: RegExp, sewing: boolean, step: string) => {
      const clean = async (selector: string) => expect(await page.locator(selector).innerText(), selector).not.toMatch(other);
      await tab('Accueil');
      await expect(page.locator('#servicesDeliveries')).toBeVisible({ visible: sewing });
      await expect(page.locator('#servicesWalkIn')).toContainText(sewing ? 'Client sans' : 'Cliente sans');
      await page.waitForTimeout(400);
      await clean('#dashboard');
      await expect(page.locator('.home-hero .eyebrow')).toContainText(sewing ? 'Couture' : 'Coiffure');
      await page.screenshot(shot(`${step}-accueil`));
      await page.locator('#servicesWalkIn').click();
      await expect(box).toContainText(robe);
      await clean('dialog.desk-dialog');
      await close();
      await tab('Agenda');
      await page.locator('#agenda').getByRole('button', { name: 'Ajouter un rendez-vous' }).click();
      await clean('dialog.desk-dialog');
      await close();
      await tab('Plus');
      await clean('#more');
      await page.locator('#moreProducts').click();
      await clean('#serviceCard');
      const row = page.locator('.product-stock-row', { hasText: robe });
      await expect(row).toContainText(sewing ? 'À l’atelier' : 'Au salon');
      await row.getByRole('button', { name: 'Modifier' }).click();
      await expect(page.locator('#serviceForm [name=name]')).toHaveValue(robe);
      await clean('#serviceCard');
      await expect(page.locator(`#serviceForm [data-trade-field=${sewing ? 'lead_days' : 'audience'}]`)).toBeVisible();
      await page.screenshot(shot(`${step}-service`));
      await page.locator('[data-service-cancel]').click();
      await tab('Plus');
      await page.locator('#moreQuotes').click();
      await expect(page.locator('#quoteOrder')).toBeVisible({ visible: sewing });
      await page.locator('#quoteAdd').click();
      await clean('dialog.desk-dialog');
      await close();
      // La commande déjà prise n'est pas perdue.
      await page.locator(`[data-quote-filter=${sewing ? 'deliver' : 'todo'}]`).click();
      await expect(page.locator('#quoteList')).toContainText(client);
      await page.screenshot(shot(`${step}-devis`));
      await tab('Plus');
      await page.locator('#more [data-open-tab=customers]').click();
    };

    await visit(HAIR, true, 'c1');
    await choose('hairdressing');
    await visit(SEWING, false, 'c2');
    await page.reload();
    await visit(SEWING, false, 'c3');
    { // rien n'est effacé
      const product = (await apiGet(request, token, '/pwa/products')).find((p: any) => p.id === service.id);
      expect(product.service.details).toMatchObject({ fabric: 'Au choix', lead_days: 7 });
    }
    await choose('tailoring');
    await visit(HAIR, true, 'c4');

    // Changé sur un autre téléphone : l'accueil suit en y revenant.
    await setTrade('hairdressing');
    await page.clock.install({ time: new Date(Date.now() + 60000) });
    await tab('Accueil');
    await expect(page.locator('#servicesDeliveries')).toBeHidden();
  } finally { await setTrade(cur.business_type); }
});
