import { test, expect, login, openTab, openMore, SELLER } from './helpers';

/**
 * Demande les deux services : Shop avec WHATZABI_ONLINE_URL et ONLINE_SHOP_BRIDGE_KEY, et Online avec la même clé,
 * sur la même base de recette, où aucune boutique en ligne n'existe encore. Lancer avec RECETTE_ONLINE=1.
 */
test.skip(!process.env.RECETTE_ONLINE, 'Service Whatzabi Online non démarré');
test.describe.configure({ mode: 'serial' });

test('le propriétaire ouvre sa boutique et arrive dans son espace', async ({ page }, testInfo) => {
  await login(page);
  await openMore(page, 'onlineShop');
  await expect(page.locator('#onlineShopNew')).toBeVisible();
  await expect(page.locator('#onlineShopNewAddress')).toContainText('/shop/');
  await page.screenshot({ path: testInfo.outputPath('boutique-1-ouvrir.png') });
  const [tab] = await Promise.all([page.waitForEvent('popup'), page.locator('#onlineShopCreate').click()]);
  await tab.waitForURL(/\/merchant$/);
  await expect(tab.getByRole('heading').first()).toBeVisible();
  await tab.waitForLoadState('networkidle');
  await tab.screenshot({ path: testInfo.outputPath('boutique-2-espace.png') });
  await expect(page.locator('#onlineShopReady')).toBeVisible();
  await expect(page.locator('#onlineShopState')).toHaveText('En ligne');
  await page.screenshot({ path: testInfo.outputPath('boutique-3-gerer.png') });
  const address = await page.locator('#onlineShopAddress').textContent();
  const shop = await page.context().newPage();
  expect((await shop.goto('http://' + address))?.status()).toBe(200);
});

test('il y retourne ensuite, la caisse restant ouverte', async ({ page }) => {
  await login(page);
  await openMore(page, 'onlineShop');
  const [tab] = await Promise.all([page.waitForEvent('popup'), page.locator('#onlineShopManage').click()]);
  await tab.waitForURL(/\/merchant$/);
  await expect(page.locator('#onlineShop')).toBeVisible();
});

test('depuis l’icône du téléphone, elle s’ouvre sans nouvel onglet', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }));
  await login(page);
  await openMore(page, 'onlineShop');
  await page.locator('#onlineShopManage').click();
  await page.waitForURL(/\/merchant$/);
});

test('sans réseau, un message clair et aucun onglet vide', async ({ page, context }) => {
  await login(page);
  await openMore(page, 'onlineShop');
  await expect(page.locator('#onlineShopManage')).toBeVisible();
  await context.setOffline(true);
  await page.locator('#onlineShopManage').click();
  await expect(page.locator('#onlineShopStatus')).toContainText('Pas de réseau');
  await expect.poll(() => context.pages().length).toBe(1);
  await expect(page.locator('#onlineShopManage')).toBeEnabled();
});

test('un vendeur ne voit pas le bouton', async ({ page }) => {
  await login(page, SELLER);
  await openTab(page, 'more');
  await page.waitForLoadState('networkidle');
  await expect(page.locator('#moreOnlineShop')).toBeHidden();
});
