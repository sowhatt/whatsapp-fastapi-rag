import { test, expect, uid, OWNER, apiToken, apiGet, apiPost } from './helpers';

test.use({ viewport: { width: 390, height: 844 }, locale: 'fr-FR' });
const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

test('les mesures du client reviennent dans une nouvelle commande et restent dans sa fiche', async ({ page, request }) => {
  const token = await apiToken(request), id = uid(), headers = { Authorization: `Bearer ${token}` };
  const phone = `01${String(Date.now()).slice(-8)}`;
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const setTrade = (business_type: string) => request.patch('/pwa/settings/commerce', { headers, data: { business_timezone: cur.business_timezone,
    shop_name: cur.shop_name, business_type, country_code: cur.country_code, active_shop_address: cur.active_shop_address } });
  await setTrade('tailoring');
  try {
    const first = await apiPost(request, token, '/pwa/quotes', { customer_name: `Afi ${id}`, customer_phone: phone, deposit_amount: 0,
      details: { garment: 'Jupe', chest: 98, waist: 82.5 }, items: [{ label: 'Jupe', unit_price: 9000 }] });
    await page.goto('/auth/metiers');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();
    await page.locator('#servicesDeliveriesAdd').click();
    const box = page.locator('dialog.desk-dialog'), field = (key: string) => box.locator(`[data-trade-field=${key}]`);
    await box.locator('[name=customer_name]').fill(`Afi ${id}`);
    await box.locator('[name=customer_phone]').fill(phone);
    await expect(box.locator('[data-known]')).toContainText('Tour de taille : 82,5 cm');
    await expect(box.locator('[data-known]')).toContainText('Notées le');
    await expect(field('chest')).toHaveValue(''); // proposées, pas mises d'office
    await field('waist').fill('85');
    await box.locator('[data-reuse]').click();
    await expect(field('chest')).toHaveValue('98');
    await expect(field('waist')).toHaveValue('85');
    await box.locator('[data-known]').scrollIntoViewIfNeeded();
    await page.screenshot(shot('n1-reprendre'));
    await field('garment').fill('Robe');
    await field('delivery_date').fill('2030-01-10');
    await box.locator('[data-k=label]').fill('Robe');
    await box.locator('[data-k=unit_price]').fill('20000');
    await box.locator('button[type=submit]').click();
    await expect(field('chest')).toBeVisible(); // pas relu : rien n'est parti
    await box.locator('[data-voice-check] input').check();
    await box.locator('button[type=submit]').click();
    await box.locator('[data-tell]').waitFor();
    await box.locator('[data-dialog-close]').click();

    await page.locator('nav').getByText('Plus', { exact: true }).last().click();
    await page.locator('#more [data-open-tab=customers]').click();
    await page.locator('[data-customer-statement]', { hasText: `Afi ${id}` }).first().click();
    const sheet = page.locator('#statementMeasures');
    await expect(sheet).toContainText('Tour de taille : 85 cm');
    await page.screenshot(shot('n2-fiche'));
    await sheet.getByRole('button', { name: 'Modifier' }).click();
    await field('chest').fill('99');
    await page.screenshot(shot('n3-modifier'));
    await box.locator('button[type=submit]').click();
    await expect(sheet).toContainText('Tour de poitrine : 99 cm');
    const quotes = await apiGet(request, token, '/pwa/quotes');
    expect(quotes.find((q: any) => q.id === first.id).details).toMatchObject({ chest: 98, waist: 82.5 });
    expect(quotes.find((q: any) => q.customer_name === `Afi ${id}` && q.id !== first.id).details).toMatchObject({ chest: 98, waist: 85 });

    // Hors couture, la fiche du client reste comme avant.
    await setTrade('hairdressing');
    await page.reload();
    await page.locator('nav').getByText('Plus', { exact: true }).last().click();
    await page.locator('#more [data-open-tab=customers]').click();
    await page.locator('[data-customer-statement]', { hasText: `Afi ${id}` }).first().click();
    await expect(page.locator('#statementBody')).not.toContainText('Chargement');
    await expect(sheet).toBeHidden();
  } finally { await setTrade(cur.business_type); }
});
