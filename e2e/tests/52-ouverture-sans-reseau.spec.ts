import { test, expect, login, uid, apiToken, apiPost, findProduct } from './helpers';
import type { Page } from '@playwright/test';

const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

/** Connexion, puis attente que l'application soit gardée sur le téléphone. */
async function ready(page: Page) {
  await login(page);
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
  await expect.poll(() => page.evaluate(async () => {
    const all = await indexedDB.databases();
    return all.some((d) => d.name === 'whatzabi-offline-start');
  })).toBe(true);
  await page.waitForLoadState('networkidle');
}
async function sell(page: Page, name: string) {
  await page.locator('#expressSearch').fill(name);
  await page.locator('#sales [data-add-product]', { hasText: name }).first().click();
  await page.locator('#expressCartBar').click();
  await page.locator('#expressValidateCart').click();
  await page.locator('#expressCheckout').click();
  await page.locator('dialog.commercial-confirm').getByRole('button', { name: 'Confirmer maintenant' }).click();
  await expect(page.locator('#toast')).toContainText('hors ligne');
}

test.describe('Ouvrir l’application sans réseau', () => {
  test('ouverture, vente, réouverture puis envoi une seule fois au retour du réseau', async ({ page, context, request }) => {
    const token = await apiToken(request);
    const name = `Coupure ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 800, purchase_price: 500, threshold: 0, stock: 10 });
    await ready(page);

    await context.setOffline(true);
    await page.reload();
    await expect(page.locator('#offlineStart')).toContainText('Pas de réseau : tu peux vendre');
    await expect(page.locator('#sales')).toBeVisible();
    await sell(page, name);
    await page.locator('#expressSearch').fill(name);
    await expect(page.locator('#expressProductGrid')).toContainText('Stock 9');
    await page.screenshot(shot('5-sans-reseau'));
    await page.locator('nav [data-tab="dashboard"]').click();
    await expect(page.locator('#sales')).toBeVisible();

    // Téléphone éteint puis rallumé, toujours sans réseau : la vente en attente compte.
    await page.reload();
    await page.locator('#expressSearch').fill(name);
    await expect(page.locator('#expressProductGrid')).toContainText('Stock 9');
    expect(Number((await findProduct(request, token, name)).stock)).toBe(10);

    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await expect.poll(async () => Number((await findProduct(request, token, name)).stock), { timeout: 30_000 }).toBe(9);
    await expect(page.locator('#offlineStart')).toBeHidden();
    await page.reload();
    await page.waitForTimeout(2500);
    expect(Number((await findProduct(request, token, name)).stock)).toBe(9);
  });

  test('session échue pendant la coupure : la vente continue, le mot de passe est demandé au retour', async ({ page, context, request }) => {
    const token = await apiToken(request);
    const name = `Echue ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name, unit: 'unité', price: 500, purchase_price: 300, threshold: 0, stock: 5 });
    await ready(page);
    await context.setOffline(true);
    const advance = (hours: number) => page.addInitScript((h) => {
      const now = Date.now.bind(Date);
      Date.now = () => now() + h * 3600_000;
    }, hours);
    await advance(5);
    await page.reload();
    await expect(page.locator('#offlineStart')).toBeVisible();
    await sell(page, name);

    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await expect(page.locator('#loginError')).toContainText('envoyer ta vente en attente');
  });

  test('trois jours sans contact, ou après déconnexion : rien ne s’ouvre', async ({ page, context }) => {
    await ready(page);
    await context.setOffline(true);
    await page.addInitScript(() => { const now = Date.now.bind(Date); Date.now = () => now() + 73 * 3600_000; });
    await page.reload();
    await expect(page.locator('#loginView')).toBeVisible();
    await expect(page.locator('#appView')).toBeHidden();
    expect(await page.evaluate(async () => {
      const db = await new Promise<IDBDatabase>((ok) => { const r = indexedDB.open('whatzabi-offline-start', 1); r.onsuccess = () => ok(r.result); });
      return new Promise((ok) => { const r = db.transaction('snapshot').objectStore('snapshot').count(); r.onsuccess = () => ok(r.result); });
    })).toBe(0);
  });
});
