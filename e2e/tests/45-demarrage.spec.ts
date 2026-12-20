import { test, expect, login, openMore, uid, apiToken, apiGet } from './helpers';

/** Jo, 8 déc. : démarrage guidé léger — carte « Démarrer », type d'activité, catégories suggérées. */

async function setType(request: any, token: string, type: string) {
  const cur = await apiGet(request, token, '/pwa/settings/commerce');
  const r = await request.patch('/pwa/settings/commerce', {
    headers: { Authorization: `Bearer ${token}` },
    data: { business_timezone: cur.business_timezone, shop_name: cur.shop_name || 'Boutique Recette', business_type: type,
            country_code: cur.country_code, active_shop_address: cur.active_shop_address },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test('carte Démarrer : type d’activité enregistré, catégories suggérées créées, étapes cochées', async ({ page, request }) => {
  const owner = await apiToken(request);
  const before = (await apiGet(request, owner, '/pwa/settings/commerce')).business_type;
  try {
    await login(page);
    const card = page.locator('#onboardingCard');
    await expect(card).toBeVisible();
    await expect(card).toContainText('Démarrer avec Whatzabi');
    await expect(card.locator('[data-onb-step="type"]')).not.toHaveClass(/done/);

    await card.locator('[data-onb-step="type"]').click();
    await page.locator('[data-onb-type="fashion"]').click();
    // Feuille des catégories suggérées pour la mode
    const sheet = page.locator('#onboardingSheet');
    await expect(sheet).toContainText('Femme');
    await expect(sheet).toContainText('Accessoires');
    await sheet.locator('input[value="Chaussures"]').uncheck();
    await page.locator('#onbCatsCreate').click();
    await expect(page.locator('#onboardingSheet')).toHaveCount(0);

    const settings = await apiGet(request, owner, '/pwa/settings/commerce');
    expect(settings.business_type).toBe('fashion');
    const names = (await apiGet(request, owner, '/pwa/categories')).map((c: any) => c.name);
    expect(names).toEqual(expect.arrayContaining(['Femme', 'Homme', 'Garçon', 'Fille', 'Accessoires']));
    expect(names).not.toContain('Chaussures');
    await expect(card.locator('[data-onb-step="type"]')).toHaveClass(/done/);
    await expect(card.locator('[data-onb-step="cats"]')).toHaveClass(/done/);
    await expect(card.locator('.onb-bar')).toHaveAttribute('aria-valuenow', /^[2-4]$/);

    // Vocabulaire et unité par défaut adaptés à la mode
    await openMore(page, 'products');
    await expect(page.locator('#moreProducts strong')).toContainText('Articles');
    await expect(page.locator('#productUnit')).toHaveValue('pièce');
  } finally {
    // Une ancienne valeur hors liste (ex. « retail ») ne peut pas être réécrite : on revient au commerce général.
    const valid = ['general_retail', 'grocery', 'pharmacy', 'restaurant_bar', 'fashion', 'beauty', 'hardware', 'electronics', 'other'];
    await setType(request, owner, valid.includes(before) ? before : 'general_retail');
  }
});

test('carte Démarrer : « Masquer » la cache durablement', async ({ page }) => {
  await login(page);
  const card = page.locator('#onboardingCard');
  await expect(card).toBeVisible();
  await card.locator('[data-onb-dismiss]').click();
  await expect(card).toBeHidden();
  await page.reload();
  await expect(page.locator('#dashboard')).toBeVisible();
  await expect(page.locator('#onboardingCard')).toBeHidden();
});

test('le vendeur ne voit pas la carte de démarrage', async ({ page }) => {
  const { SELLER } = await import('./helpers');
  await login(page, SELLER);
  await expect(page.locator('#dashboard')).toBeVisible();
  await expect(page.locator('#onboardingCard')).toBeHidden();
});
