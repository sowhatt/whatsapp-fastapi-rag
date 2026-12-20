import { test as base, expect, type Page, type APIRequestContext } from '@playwright/test';

export const OWNER = {
  phone: process.env.RECETTE_OWNER_PHONE || '22990000001',
  password: process.env.RECETTE_PASSWORD || 'Recette2026!',
};
export const SELLER = {
  phone: process.env.RECETTE_SELLER_PHONE || '22990000002',
  password: process.env.RECETTE_PASSWORD || 'Recette2026!',
};

/** Suffixe unique pour que chaque exécution crée ses propres données. */
export const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

/** Erreurs JavaScript non interceptées : toute erreur fait échouer le test. */
export const test = base.extend<{ pageErrors: string[] }>({
  pageErrors: [async ({ page }, use) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await use(errors);
    expect(errors, 'Erreurs JavaScript dans la PWA').toEqual([]);
  }, { auto: true }],
});
export { expect };

export async function login(page: Page, who = OWNER) {
  await page.goto('/auth/app');
  await page.locator('#phone').fill(who.phone);
  await page.locator('#password').fill(who.password);
  await page.locator('#loginForm button[type=submit]').click();
  await expect(page.locator('#appView')).toBeVisible();
  await expect(page.locator('#loginView')).toBeHidden();
}

/** Ouvre un onglet de la barre du bas (dashboard, sales, activity, more). */
export async function openTab(page: Page, tab: 'dashboard' | 'sales' | 'activity' | 'more') {
  await page.locator(`nav [data-tab="${tab}"], [data-tab="${tab}"]`).first().click();
  await expect(page.locator(`#${tab}`)).toBeVisible();
}

/** Ouvre un panneau du menu « Plus ». */
export async function openMore(page: Page, panel: string) {
  await openTab(page, 'more');
  await page.locator(`#more [data-open-tab="${panel}"]`).click();
  await expect(page.locator(`#${panel}`)).toBeVisible();
}

export async function toastText(page: Page) {
  const t = page.locator('#toast');
  await expect(t).toBeVisible();
  return (await t.textContent())?.trim() || '';
}

// ---------- Accès API (préparation de données et vérifications serveur) ----------

export async function apiToken(request: APIRequestContext, who = OWNER) {
  const r = await request.post('/auth/login', { data: { whatsapp_number: who.phone, password: who.password } });
  expect(r.ok()).toBeTruthy();
  return (await r.json()).access_token as string;
}

export async function apiGet(request: APIRequestContext, token: string, path: string) {
  const r = await request.get(path, { headers: { Authorization: `Bearer ${token}` } });
  expect(r.ok(), `${path} → ${r.status()}`).toBeTruthy();
  return r.json();
}

export async function apiPost(request: APIRequestContext, token: string, path: string, data: unknown) {
  const r = await request.post(path, { headers: { Authorization: `Bearer ${token}` }, data });
  expect(r.ok(), `${path} → ${r.status()} ${await r.text()}`).toBeTruthy();
  return r.json();
}

export async function findProduct(request: APIRequestContext, token: string, name: string) {
  const list = await apiGet(request, token, '/pwa/products');
  return (list as any[]).find((p) => p.name === name);
}
