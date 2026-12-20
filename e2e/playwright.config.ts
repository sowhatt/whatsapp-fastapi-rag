import { defineConfig, devices } from '@playwright/test';

/**
 * Recette Playwright — Whatzabi Shop (PWA commerçant).
 *
 * Par défaut la suite vise une instance locale montée sur une base de recette
 * indépendante (voir e2e/README.md). Pour viser un autre environnement :
 *   RECETTE_BASE_URL=https://... RECETTE_OWNER_PHONE=... RECETTE_PASSWORD=... npx playwright test
 * Ne jamais lancer la suite contre la base pilote : elle crée des ventes, achats et dépenses.
 */
export default defineConfig({
  testDir: './tests',
  // Les parcours partagent une seule boutique : on les exécute en série pour
  // que les montants vérifiés (stock, créances, dépenses) restent déterministes.
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ['list'],
    ['html', { outputFolder: 'rapport-recette', open: 'never' }],
    ['json', { outputFile: 'rapport-recette/resultats.json' }],
  ],
  use: {
    baseURL: process.env.RECETTE_BASE_URL || 'http://localhost:8000',
    locale: 'fr-FR',
    timezoneId: 'Africa/Porto-Novo',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    // Les commerçants utilisent surtout des Android d'entrée de gamme.
    { name: 'android', use: { ...devices['Pixel 5'] } },
  ],
});
