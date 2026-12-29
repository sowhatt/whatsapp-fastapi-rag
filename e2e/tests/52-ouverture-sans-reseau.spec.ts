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
    await expect(page.locator('#offlineStart')).toContainText('Pas de réseau : vous pouvez vendre');
    await expect(page.locator('#sales')).toBeVisible();
    await sell(page, name);

    // Reçu tout de suite, sans réseau : référence provisoire, jamais un numéro définitif.
    await page.screenshot(shot('8-vente-sans-reseau'));
    await page.locator('#pendingOffer').getByRole('button', { name: 'Voir le reçu' }).click();
    const receipt = page.frameLocator('#pendingReceipt iframe').locator('body');
    await expect(receipt).toContainText(name);
    await expect(receipt).toContainText(/Référence : T-[0-9A-F]{6}/);
    await expect(receipt).toContainText('pas une facture normalisée');
    expect(await receipt.innerText()).not.toMatch(/#\d|NIM|MECeF/);
    const reference = (await receipt.innerText()).match(/T-[0-9A-F]{6}/)![0];
    await page.screenshot(shot('9-recu-sans-reseau'));
    await page.locator('#pendingReceipt [data-close]').click();
    await expect(page.locator('#pendingSales')).toContainText('En attente du réseau');
    await expect(page.locator('#offlineWaiting')).toContainText('1 vente pas encore envoyée');
    await page.locator('#offlineWaiting [data-show-pending]').click();
    await expect(page.locator('#pendingSales')).toBeInViewport();
    await page.screenshot(shot('10-ventes-en-attente'));

    await page.locator('#expressSearch').fill(name);
    await expect(page.locator('#expressProductGrid')).toContainText('Stock 9');
    await page.screenshot(shot('5-sans-reseau'));
    await page.locator('nav [data-tab="dashboard"]').click();
    await expect(page.locator('#sales')).toBeVisible();

    // Téléphone éteint puis rallumé, toujours sans réseau : la vente en attente compte.
    await page.reload();
    await page.locator('#expressSearch').fill(name);
    await expect(page.locator('#expressProductGrid')).toContainText('Stock 9');
    await page.locator('#pendingSales [data-pending-receipt]').first().click();
    await expect(page.frameLocator('#pendingReceipt iframe').locator('body')).toContainText(reference);
    await page.keyboard.press('Escape');
    expect(Number((await findProduct(request, token, name)).stock)).toBe(10);

    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await expect.poll(async () => Number((await findProduct(request, token, name)).stock), { timeout: 30_000 }).toBe(9);
    await expect(page.locator('#offlineStart')).toBeHidden();
    await expect(page.locator('#pendingSales')).toBeHidden();
    await expect(page.locator('#pendingOffer')).toHaveCount(0);
    // La même référence figure sur le reçu définitif.
    await page.locator('#saleList [data-sale-actions]').first().click();
    const popup = page.waitForEvent('popup');
    await page.locator('#saleReceiptBtn').click();
    await expect((await popup).locator('body')).toContainText(reference);
    await (await popup).close();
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
    await expect(page.locator('#loginError')).toContainText('envoyer votre vente en attente');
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

  test('ouverture par l’icône : annoncée prête, puis lancée à froid sans réseau, même avec des paramètres', async ({ page, context }) => {
    await ready(page);
    await expect(page.locator('#offlineReady')).toHaveText('✓ Prêt à s’ouvrir sans réseau');
    await page.screenshot(shot('12-pret'));
    await context.setOffline(true);
    await page.close();
    for (const url of ['/auth/app', '/auth/app?source=icone']) {
      const cold = await context.newPage();
      await cold.goto(url);
      await expect(cold.locator('#offlineStart')).toContainText('Pas de réseau');
      await expect(cold.locator('#offlineReady')).toBeHidden();
      await cold.close();
    }
  });

  test('réseau présent mais muet : les fichiers gardés s’ouvrent sans attendre', async ({ page, context }) => {
    await ready(page);
    await expect(page.locator('#offlineReady')).toHaveAttribute('data-status', 'yes');
    let asked = 0;
    await context.route(/\/auth\/.*\?v=/, (route) => { asked++; return route.abort(); });
    await page.reload();
    await expect(page.locator('#appView')).toBeVisible();
    expect(asked).toBe(0);
  });
});
