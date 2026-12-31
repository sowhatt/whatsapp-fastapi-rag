import { test, expect, login, openMore, openTab, uid, apiToken, apiGet, apiPost } from './helpers';
import type { APIRequestContext } from '@playwright/test';

const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png`, fullPage: true } : {};
test.describe.configure({ mode: 'serial' });

async function setTrade(request: APIRequestContext, token: string, business_type: string) {
  const headers = { Authorization: `Bearer ${token}` };
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const r = await request.patch('/pwa/settings/commerce', { headers, data: {
    business_timezone: cur.business_timezone, shop_name: cur.shop_name || 'Recette', business_type,
    country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test.describe('Métiers de service', () => {
  test.afterAll(async ({ request }) => { await setTrade(request, await apiToken(request), 'general_retail'); });

  test('un vendeur de produits ne voit ni agenda, ni devis, ni fiche service', async ({ page, request }) => {
    const token = await apiToken(request);
    await setTrade(request, token, 'grocery');
    await login(page);
    await openTab(page, 'more');
    await expect(page.locator('#moreProducts')).toBeVisible();
    await page.waitForTimeout(500);
    await expect(page.locator('#moreAgenda')).toBeHidden();
    await expect(page.locator('#moreQuotes')).toBeHidden();
    await openMore(page, 'products');
    await expect(page.locator('#serviceSwitch')).toBeHidden();
    await expect(page.locator('#productForm')).toBeVisible();
    const refused = await request.get('/pwa/quotes', { headers: { Authorization: `Bearer ${token}` } });
    expect(refused.status()).toBe(403);
  });

  test('choisir Coiffure fait apparaître les champs, le coût se calcule et le service se vend sans stock', async ({ page, request }) => {
    const token = await apiToken(request), name = `Tresses ${uid()}`;
    const gel = await apiPost(request, token, '/pwa/products', { name: `Gel ${uid()}`, unit: 'pot', price: 3000, purchase_price: 2000, stock: 5 });
    await login(page);
    await openTab(page, 'more');
    await page.locator('#moreSettings').click();
    await expect(page.locator('#settingsBusinessName')).not.toHaveValue('');
    await page.locator('#settingsBusinessType').selectOption('hairdressing');
    await expect(page.locator('#settingsTradeHelp')).toContainText('agenda et les devis');
    await page.screenshot(shot('1-parametres'));
    await page.locator('#settingsSaveBtn').click();
    await expect(page.locator('#toast')).toContainText('Paramètres enregistrés');
    await openTab(page, 'more');
    await expect(page.locator('#moreAgenda')).toBeVisible();
    await expect(page.locator('#moreQuotes')).toBeVisible();
    await page.screenshot(shot('2-ecran-plus'));

    await openMore(page, 'products');
    const form = page.locator('#serviceForm');
    await expect(form).toBeVisible();
    await expect(page.locator('#productForm')).toBeHidden();
    await expect(form.locator('[data-trade-field=audience]')).toBeVisible();
    await form.locator('[name=name]').fill(name);
    await form.locator('[name=price]').fill('10000');
    await form.locator('[name=hours]').fill('3');
    await form.locator('[name=hour_value]').fill('1000');
    await form.locator('[data-supply-add]').click();
    await form.locator('[data-supply-product]').selectOption(String(gel.id));
    await form.locator('[data-supply-uses]').fill('10');
    await expect(page.locator('#serviceCost')).toContainText(/Coût du service3.200/);
    await expect(page.locator('#serviceCost')).toContainText(/Bénéfice, votre temps déjà payé6.800/);
    await page.screenshot(shot('3-fiche-service'));
    await form.locator('[type=submit]').click();
    await expect(page.locator('#toast')).toContainText('ajouté');
    await page.locator('#productSearch').fill(name);
    await expect(page.locator('#productList')).toContainText('3 h · Au salon');
    await expect(page.locator('#productList')).not.toContainText('Réapprovisionner');

    await page.locator('[data-edit-service]').click();
    await expect(form.locator('[name=name]')).toHaveValue(name);
    await expect(form.locator('[data-supply-uses]')).toHaveValue('10');
    await form.locator('[data-service-cancel]').click();
    await page.locator('[data-service-mode=product]').click();
    await expect(page.locator('#productForm')).toBeVisible();

    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(name);
    const tile = page.locator('#expressProductGrid [data-add-product]').first();
    await expect(tile).toContainText('3 h');
    await expect(tile).not.toContainText('Stock');
    await tile.click();
    await page.locator('#expressCartBar').click();
    await expect(page.locator('#expressCart')).not.toContainText('Stock');
    await page.locator('#expressValidateCart').click();
    await page.locator('#expressCheckout').click();
    await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
    await expect(page.locator('#toast')).toContainText('Vente express enregistrée');
    const finance = await apiGet(request, token, '/pwa/finance/overview?period=today');
    expect(finance.activity.labour_value).toBeGreaterThanOrEqual(3000);
  });

  test('agenda : ajouter, refuser un chevauchement, encaisser', async ({ page, request }) => {
    const token = await apiToken(request), client = `Afi ${uid()}`;
    const service = await apiPost(request, token, '/pwa/services', { name: `Coupe ${uid()}`, price: 3000, duration_minutes: 45, hour_value: 1000 });
    await apiPost(request, token, '/pwa/customers', { name: client, phone: '0190123456', debt: 0 });
    await login(page);
    await openMore(page, 'agenda');
    const day = (await page.locator('#agendaDays .on').getAttribute('data-agenda-day'))!;
    const add = async (time: string, who: string) => {
      await page.locator('#agendaAdd').click();
      const box = page.locator('.desk-dialog');
      await box.locator('[name=customer_name]').fill(who);
      await box.locator('[name=customer_name]').blur();
      await box.locator('[name=product_id]').selectOption(String(service.id));
      await expect(box.locator('[name=duration]')).toHaveValue('45');
      await expect(box.locator('[name=date]')).toHaveValue(day);
      await box.locator('[name=time]').fill(time);
      return box;
    };
    const minute = String(Math.floor(Math.random() * 14)).padStart(2, '0');
    let box = await add(`05:${minute}`, client);
    await expect(box.locator('[name=customer_phone]')).toHaveValue('0190123456');
    await page.screenshot(shot('4-nouveau-rendez-vous'));
    await box.locator('[type=submit]').click();
    await expect(box).toHaveCount(0);
    box = await add('05:20', `Bio ${uid()}`);
    await box.locator('[type=submit]').click();
    await expect(box.locator('.desk-error')).toContainText('déjà un rendez-vous');
    await box.locator('[name=time]').fill('07:00');
    await box.locator('[type=submit]').click();
    await expect(box).toHaveCount(0);
    const card = page.locator('.agenda-item', { hasText: client });
    await expect(card.locator('a[href^="https://wa.me/2290190123456"]')).toBeVisible();
    await page.screenshot(shot('5-agenda'));
    await card.getByRole('button', { name: 'Encaisser' }).click();
    await expect(page.locator('#sales')).toBeVisible();
    await expect(page.locator('#expressCart')).toContainText('Coupe');
    await expect(page.locator('#expressCustomer option:checked')).toContainText(client);
    await openMore(page, 'agenda');
    await expect(page.locator('.agenda-item', { hasText: client })).toContainText('Terminé');
  });

  test('devis : écrire, envoyer, le client accepte sur son téléphone, puis vente avec acompte', async ({ page, request, browser }) => {
    const client = `Chantal ${uid()}`;
    await login(page);
    await openMore(page, 'quotes');
    await page.locator('#quoteAdd').click();
    const box = page.locator('.desk-dialog');
    await box.locator('[name=customer_name]').fill(client);
    await box.locator('[name=customer_phone]').fill('01 90 77 88 99');
    await box.locator('[data-trade-field=style]').fill('Chignon de mariage');
    await box.locator('[data-k=label]').fill('Coiffure de la mariée');
    await box.locator('[data-k=unit_price]').fill('25000');
    await box.locator('[data-k=unit_cost]').fill('9000');
    await expect(box.locator('[data-sum]')).toContainText(/Votre bénéfice16.000/);
    await box.locator('[name=deposit]').fill('10000');
    await page.screenshot(shot('6-nouveau-devis'));
    await box.locator('[type=submit]').click();
    // L'envoi est proposé dès l'enregistrement ; il reste possible plus tard, depuis la fiche.
    await expect(box.getByRole('link', { name: 'Envoyer le devis' })).toBeVisible();
    await page.screenshot(shot('6b-envoyer'));
    await box.getByRole('button', { name: 'Envoyer plus tard' }).click();
    await expect(box).toHaveCount(0);
    const card = page.locator('.quote-card', { hasText: client });
    await expect(card).toContainText('À envoyer');
    const wa = card.getByRole('link', { name: 'Envoyer le devis' });
    const url = decodeURIComponent((await wa.getAttribute('href'))!).match(/https?:\/\/[^ ]+\/devis\/[\w-]+/)![0];
    expect((await request.get(url)).status()).toBe(404);
    // Le lien ouvre WhatsApp dans un autre onglet ; on ne quitte pas l'application.
    await page.context().route('https://wa.me/**', (route) => route.fulfill({ body: 'ok' }));
    await wa.click();
    await page.locator('[data-quote-filter=sent]').click();
    await expect(card).toContainText('Envoyé');
    await page.screenshot(shot('7-devis'));

    const phone = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const guest = await phone.newPage();
    await guest.goto(url);
    await expect(guest.locator('body')).toContainText('Chignon de mariage');
    await expect(guest.locator('body')).not.toContainText(/9.000/);
    await guest.screenshot(shot('8-devis-vu-par-le-client'));
    await guest.getByRole('button', { name: 'J’accepte ce devis' }).click();
    await expect(guest.locator('.state')).toContainText('Vous avez accepté');
    await phone.close();

    await openMore(page, 'quotes');
    await page.locator('[data-quote-filter=todo]').click();
    await expect(card).toContainText('Accepté');
    await card.getByRole('button', { name: 'Faire la vente' }).click();
    await expect(box.locator('[name=paid]')).toHaveValue('10000');
    await box.locator('[type=submit]').click();
    await expect(box).toHaveCount(0);
    const token = await apiToken(request);
    const quote = (await apiGet(request, token, '/pwa/quotes')).find((q: any) => q.customer_name === client);
    expect(quote.status).toBe('sold');
    const sale = (await apiGet(request, token, '/pwa/sales')).find((s: any) => s.id === quote.sale_id);
    expect([sale.total_amount, sale.paid_amount, sale.remaining_amount]).toEqual([25000, 10000, 15000]);
  });

  for (const [trade, field] of [['tailoring', 'fabric'], ['plumbing', 'travel']]) {
    test(`le métier ${trade} a ses propres champs`, async ({ page, request }) => {
      await setTrade(request, await apiToken(request), trade);
      await login(page);
      await openMore(page, 'products');
      await expect(page.locator(`#serviceForm [data-trade-field=${field}]`)).toBeVisible();
      await openMore(page, 'quotes');
      await page.locator('#quoteAdd').click();
      await expect(page.locator(`.desk-dialog [data-trade-field=${trade === 'tailoring' ? 'chest' : 'problem'}]`)).toBeVisible();
      await page.screenshot(shot(`9-devis-${trade}`));
    });
  }
});
