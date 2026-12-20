import { test, expect, login, openTab, apiToken, apiPost, SELLER } from './helpers';

/** Accueil : 8 chiffres + 4 actions rapides, rangés 2 par 2 (Marge et Caisse ajoutées). */

test('accueil propriétaire : 8 chiffres et 4 actions, Marge et Caisse présentes', async ({ page, request }) => {
  await login(page);
  await openTab(page, 'dashboard');
  await expect(page.locator('.home-stats > :visible')).toHaveCount(8);
  await expect(page.locator('.home-actions > :visible')).toHaveCount(4);
  await expect(page.locator('#statMarginCard')).toBeVisible();
  await expect(page.locator('#statMarginCard')).toContainText('Marge');
  await expect(page.locator('#statCashCard')).toBeVisible();
  await expect(page.locator('#statCash')).toHaveText(/Ouverte|Fermée/);
  // Ancienne action rapide retirée : la carte Stock intelligent 360 ouvre déjà l'écran
  await expect(page.locator('#quickStock')).toHaveCount(0);
  await page.locator('#statCashCard').click();
  await expect(page.locator('#cash')).toBeVisible();
});

test('accueil vendeur : pas de marge, carte Caisse visible', async ({ page }) => {
  await login(page, SELLER);
  await openTab(page, 'dashboard');
  await expect(page.locator('#statMarginCard')).toBeHidden();
  await expect(page.locator('#statCashCard')).toBeVisible();
});
