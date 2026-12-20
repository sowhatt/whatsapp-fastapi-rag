import { test, expect, login, OWNER, SELLER } from './helpers';

test.describe('Connexion', () => {
  test('la page de connexion s’affiche', async ({ page }) => {
    await page.goto('/auth/app');
    await expect(page.locator('#loginView h1')).toHaveText('Whatzabi');
    await expect(page.locator('#phone')).toBeVisible();
    await expect(page.locator('#password')).toBeVisible();
    await expect(page.locator('#appView')).toBeHidden();
  });

  test('mot de passe erroné : message d’erreur, pas d’accès', async ({ page }) => {
    await page.goto('/auth/app');
    await page.locator('#phone').fill(OWNER.phone);
    await page.locator('#password').fill('MauvaisMotDePasse');
    await page.locator('#loginForm button[type=submit]').click();
    await expect(page.locator('#loginError')).not.toBeEmpty();
    await expect(page.locator('#appView')).toBeHidden();
  });

  test('numéro inconnu refusé', async ({ page }) => {
    await page.goto('/auth/app');
    await page.locator('#phone').fill('22999999999');
    await page.locator('#password').fill(OWNER.password);
    await page.locator('#loginForm button[type=submit]').click();
    await expect(page.locator('#loginError')).not.toBeEmpty();
    await expect(page.locator('#appView')).toBeHidden();
  });

  test('le propriétaire se connecte et voit sa boutique', async ({ page }) => {
    await login(page);
    await expect(page.locator('#identityCard')).toContainText('Boutique Recette');
    await expect(page.locator('#identityCard')).toContainText('Propriétaire');
  });

  test('la session survit à un rechargement de page', async ({ page }) => {
    await login(page);
    await page.reload();
    await expect(page.locator('#appView')).toBeVisible();
    await expect(page.locator('#identityCard')).toContainText('Boutique Recette');
  });

  test('la déconnexion ramène à l’écran de connexion', async ({ page }) => {
    await login(page);
    await page.locator('#logoutBtn').click();
    await expect(page.locator('#loginView')).toBeVisible();
    await page.reload();
    await expect(page.locator('#appView')).toBeHidden();
  });

  test('le vendeur se connecte avec son propre rôle', async ({ page }) => {
    await login(page, SELLER);
    await expect(page.locator('#identityCard')).toContainText('Vendeur');
    await expect(page.locator('#identityCard')).not.toContainText('Propriétaire Recette');
  });
});
