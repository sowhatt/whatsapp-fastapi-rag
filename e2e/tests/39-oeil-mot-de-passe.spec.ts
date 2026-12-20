import { test, expect, OWNER } from './helpers';

test.describe('Connexion : afficher le mot de passe', () => {
  test('l’œil montre puis recache la saisie, et la connexion fonctionne toujours', async ({ page }) => {
    await page.goto('/auth/app');
    const password = page.locator('#password');
    await page.locator('#phone').fill(OWNER.phone);
    await password.fill(OWNER.password);

    const eye = page.locator('#loginForm .pw-toggle');
    await expect(eye, 'ANOMALIE : aucun bouton pour voir le mot de passe').toBeVisible();
    await expect(password).toHaveAttribute('type', 'password');

    await eye.click();
    await expect(password).toHaveAttribute('type', 'text');
    await expect(password).toHaveValue(OWNER.password);
    await expect(eye).toHaveAttribute('aria-pressed', 'true');

    await eye.click();
    await expect(password).toHaveAttribute('type', 'password');

    // Le champ reste utilisable : la connexion aboutit.
    await page.locator('#loginForm button[type="submit"]').click();
    await expect(page.locator('#appView')).toBeVisible({ timeout: 15000 });
  });
});
