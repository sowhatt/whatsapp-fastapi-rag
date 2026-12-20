import { test, expect, login, openTab, uid, apiToken, apiPost, findProduct, apiGet } from './helpers';
import type { Page, APIRequestContext } from '@playwright/test';

async function createProduct(request: APIRequestContext, name: string, price: number, stock: number) {
  const token = await apiToken(request);
  return apiPost(request, token, '/pwa/products', {
    name, unit: 'unité', price, purchase_price: Math.round(price * 0.7), threshold: 1, stock,
  });
}

async function addToCart(page: Page, name: string, times = 1) {
  await openTab(page, 'sales');
  await page.locator('#expressSearch').fill(name);
  const card = page.locator(`#sales [data-add-product]`, { hasText: name }).first();
  for (let i = 0; i < times; i++) await card.click();
}

async function goToPayment(page: Page) {
  await page.locator('#expressCartBar').click();
  await expect(page.locator('#expressCartStep')).toBeVisible();
  await page.locator('#expressValidateCart').click();
  await expect(page.locator('#expressPaymentStep')).toBeVisible();
}

async function confirmSale(page: Page) {
  await page.locator('#expressCheckout').click();
  const dialog = page.locator('dialog.commercial-confirm');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
  await expect(page.locator('#toast')).toContainText('Vente express enregistrée');
}

test.describe('Vente express (caisse)', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('vente comptoir payée en espèces : reçu, stock décrémenté', async ({ page, request }) => {
    const name = `Coca recette ${uid()}`;
    await createProduct(request, name, 500, 10);
    await page.reload();

    await addToCart(page, name, 3);
    await expect(page.locator('#expressCartBarCount')).toContainText('1');
    await expect(page.locator('#expressCartBarUnits')).toContainText('3');
    await expect(page.locator('#expressCartBarTotal')).toContainText(/1[\s  .]?500/);

    await goToPayment(page);
    await expect(page.locator('#expressPaymentTotal')).toContainText(/1[\s  .]?500/);
    await confirmSale(page);

    await expect(page.locator('#commercialReceipt')).toContainText('Vente remise');
    const p = await findProduct(request, await apiToken(request), name);
    expect(Number(p.stock)).toBe(7);
  });

  test('rendu de monnaie : espèces remises affichées dans la confirmation', async ({ page, request }) => {
    const name = `Fanta recette ${uid()}`;
    await createProduct(request, name, 700, 5);
    await page.reload();
    await addToCart(page, name, 1);
    await goToPayment(page);
    await page.locator('#expressTendered').fill('1000');
    await page.locator('#expressCheckout').click();
    const dialog = page.locator('dialog.commercial-confirm');
    await expect(dialog).toContainText('Remis');
    await expect(dialog).toContainText(/Rendu\s+300/);
    await dialog.getByRole('button', { name: 'Revenir à la saisie' }).click();
    await expect(dialog).toHaveCount(0);
  });

  test('espèces remises insuffisantes : vente bloquée', async ({ page, request }) => {
    const name = `Malta recette ${uid()}`;
    await createProduct(request, name, 700, 5);
    await page.reload();
    await addToCart(page, name, 1);
    await goToPayment(page);
    await page.locator('#expressTendered').fill('500');
    await page.locator('#expressCheckout').click();
    await expect(page.locator('#toast')).toContainText('espèces remises doivent couvrir');
    const p = await findProduct(request, await apiToken(request), name);
    expect(Number(p.stock)).toBe(5);
  });

  test('impossible d’ajouter plus que le stock disponible', async ({ page, request }) => {
    const name = `Biscuit recette ${uid()}`;
    await createProduct(request, name, 200, 2);
    await page.reload();
    await addToCart(page, name, 3);
    await expect(page.locator('#toast')).toContainText('Stock insuffisant');
    await expect(page.locator('#expressCartBarUnits')).toContainText('2');
  });

  test('produit en rupture : bouton d’ajout désactivé', async ({ page, request }) => {
    const name = `Rupture recette ${uid()}`;
    await createProduct(request, name, 200, 0);
    await page.reload();
    await openTab(page, 'sales');
    await page.locator('#expressSearch').fill(name);
    const card = page.locator('#sales [data-add-product]', { hasText: name }).first();
    await expect(card).toBeDisabled();
    await expect(page.locator('#expressCartBar')).toBeHidden();
  });

  test('vente à crédit sans client : refusée', async ({ page, request }) => {
    const name = `Lait recette ${uid()}`;
    await createProduct(request, name, 1500, 5);
    await page.reload();
    await addToCart(page, name, 1);
    await goToPayment(page);
    await page.locator('#expressChannel').selectOption('credit');
    await page.locator('#expressCheckout').click();
    await expect(page.locator('#toast')).toContainText('Choisissez un client');
  });

  test('vente à crédit avec client et échéance : créance enregistrée', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Pagne recette ${uid()}`;
    const client = `Client crédit ${uid()}`;
    await createProduct(request, name, 12000, 3);
    const customer = await apiPost(request, token, '/pwa/customers', { name: client, phone: '22963000000' });
    await page.reload();

    await addToCart(page, name, 1);
    await goToPayment(page);
    await page.locator('#expressCustomer').selectOption({ label: client });
    await page.locator('#expressChannel').selectOption('credit');
    await page.locator('[data-due-days="7"]').click();
    await expect(page.locator('#expressDueDate')).not.toHaveValue('');
    await confirmSale(page);

    const receipt = page.locator('#commercialReceipt');
    await expect(receipt).toContainText(/Reste\s+12[\s  .]?000/);
    const debt = await apiGet(request, token, `/pwa/customers/${customer.id}/debt`);
    expect(Number(debt.debt)).toBe(12000);
  });

  test('paiement partiel : reste à payer correct', async ({ page, request }) => {
    const token = await apiToken(request);
    const name = `Tissu recette ${uid()}`;
    const client = `Client partiel ${uid()}`;
    await createProduct(request, name, 10000, 3);
    await apiPost(request, token, '/pwa/customers', { name: client, phone: '22964000000' });
    await page.reload();

    await addToCart(page, name, 1);
    await goToPayment(page);
    await page.locator('#expressCustomer').selectOption({ label: client });
    await page.locator('#expressChannel').selectOption('partial');
    await page.locator('#expressPaidAmount').fill('4000');
    await page.locator('[data-due-days="15"]').click();
    await confirmSale(page);
    await expect(page.locator('#commercialReceipt')).toContainText(/Payé\s+4[\s  .]?000/);
    await expect(page.locator('#commercialReceipt')).toContainText(/Reste\s+6[\s  .]?000/);
  });

  test('la vente apparaît dans l’activité', async ({ page, request }) => {
    const name = `Pain recette ${uid()}`;
    await createProduct(request, name, 250, 10);
    await page.reload();
    await addToCart(page, name, 2);
    await goToPayment(page);
    await confirmSale(page);
    await openTab(page, 'activity');
    await expect(page.locator('#activity')).toContainText('Vente #');
  });

  test('le panier est conservé après rechargement (brouillon)', async ({ page, request }) => {
    const name = `Brouillon recette ${uid()}`;
    await createProduct(request, name, 400, 10);
    await page.reload();
    await addToCart(page, name, 2);
    await page.reload();
    await openTab(page, 'sales');
    await expect(page.locator('#expressCartBarUnits')).toContainText('2');
  });
});
