import { test, expect, login, uid, apiToken, apiPost } from './helpers';
import type { Page } from '@playwright/test';

/** Vente vocale : « vends 2 » transcrit « vingt-deux » → l'appli demande 2 ou 22. */

async function speak(page: Page, transcript: string) {
  await page.locator('#voiceNavBtn').click();
  await expect(page.locator('#voiceSheet')).toBeVisible();
  await expect(page.locator('#voiceStatus')).toContainText('2 cocas');
  // Simule la transcription (le micro n'existe pas dans la recette).
  await page.evaluate((text) => {
    document.getElementById('voiceTranscript')!.textContent = text;
    document.getElementById('voiceTranscriptBox')!.hidden = false;
    document.getElementById('voiceReviewActions')!.hidden = false;
  }, transcript);
  await page.locator('#voiceContinueBtn').click();
}

test.describe('Vente vocale', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      (window as any).__voiceLines = [];
      Object.defineProperty(window, 'whatzabiExpressAddVoiceLines', {
        configurable: true,
        get: () => (lines: any[]) => { (window as any).__voiceLines.push(...lines); return { added: lines.length }; },
        set: () => {},
      });
    });
  });

  test('« Vingt-deux cocas » : choix 2 ou 22, puis panier', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Cocavocal${uid()}`;
    const product = await apiPost(request, token, '/pwa/products', {
      name, unit: 'bouteille', price: 500, purchase_price: 300, threshold: 0, stock: 50,
    });
    await login(page);
    await speak(page, `Vingt-deux ${name}`);
    const box = page.locator('.voice-ambiguity');
    await expect(box).toContainText('2');
    await expect(box).toContainText('22');
    await box.getByRole('button', { name: new RegExp(`^2 ${name}`) }).click();
    await expect.poll(() => page.evaluate(() => (window as any).__voiceLines)).toEqual([
      { product_id: product.id, quantity: 2 },
    ]);
  });

  test('« 2 cocas » sans « vends » : vente directe ; « trente-trois » compris', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Painvocal${uid()}`;
    const product = await apiPost(request, token, '/pwa/products', {
      name, unit: 'unité', price: 100, purchase_price: 50, threshold: 0, stock: 99,
    });
    await login(page);
    await speak(page, `2 ${name}`);
    await expect(page.locator('.voice-ambiguity')).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => (window as any).__voiceLines)).toEqual([
      { product_id: product.id, quantity: 2 },
    ]);
    await speak(page, `trente-trois ${name}`);
    await expect.poll(() => page.evaluate(() => (window as any).__voiceLines.length)).toBe(2);
    expect((await page.evaluate(() => (window as any).__voiceLines))[1]).toEqual({ product_id: product.id, quantity: 33 });
  });
});
