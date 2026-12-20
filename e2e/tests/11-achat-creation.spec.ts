import { test, expect, login, openMore, uid, apiToken, apiPost, apiGet, findProduct } from './helpers';
import type { Page } from '@playwright/test';

/** Règle métier : à l'achat, si le fournisseur ou le produit n'existe pas, on le crée sans quitter l'écran. */

async function openPurchase(page: Page) {
  await openMore(page, 'purchases');
  await page.locator('#purchaseOpenProductsBtn').click();
  await expect(page.locator('#purchaseProductEditor')).toBeVisible();
}

async function newProductInline(page: Page, name: string, cost: string, price: string) {
  await page.locator('#purchaseProductSearch').fill(name);
  await page.locator('#purchaseCreateProductBtn').click();
  await expect(page.locator('#purchaseNewProduct')).toBeVisible();
  await expect(page.locator('#purchaseNewProductName')).toHaveValue(name);
  await page.locator('#purchaseNewProductCost').fill(cost);
  await page.locator('#purchaseNewProductPrice').fill(price);
  await page.locator('#purchaseSaveProductBtn').click();
  await expect(page.locator('#purchaseNewProduct')).toBeHidden();
  await expect(page.locator('#purchaseProduct option:checked')).toContainText(name);
}

async function addLine(page: Page, qty: string, cost: string) {
  await page.locator('#purchaseQty').fill(qty);
  await page.locator('#purchaseUnitCost').fill(cost);
  await page.locator('#purchaseAddLineBtn').click();
}

async function newSupplierInline(page: Page, name: string) {
  await page.locator('#purchaseCreateSupplierBtn').click();
  await expect(page.locator('#purchaseNewSupplier')).toBeVisible();
  await page.locator('#purchaseNewSupplierName').fill(name);
  await page.locator('#purchaseNewSupplierPhone').fill('22967000000');
  await page.locator('#purchaseSaveSupplierBtn').click();
  await expect(page.locator('#purchaseSupplier option:checked')).toHaveText(name);
}

async function submitPurchase(page: Page) {
  await page.locator('#purchaseSubmitBtn').click();
  const dialog = page.locator('dialog.commercial-confirm');
  if (await dialog.waitFor({ timeout: 3000 }).then(() => true, () => false)) {
    await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();
  }
}

test.describe('Achat : fournisseur et produit créés à la volée', () => {
  test.beforeEach(async ({ page }) => { await login(page); });

  test('nouveau fournisseur + nouveau produit, achat À CRÉDIT : sans quitter l’écran d’achat', async ({ page, request }) => {
    const product = `Produit neuf ${uid()}`;
    const supplier = `Fournisseur neuf ${uid()}`;
    await openPurchase(page);
    await newProductInline(page, product, '4000', '5500');
    await addLine(page, '3', '4000');
    await expect(page.locator('#purchaseCart')).toContainText(product);

    await page.locator('#purchasePaymentMode').selectOption('credit');
    await newSupplierInline(page, supplier);
    // On n'a jamais quitté l'écran Achats et le panier est intact
    await expect(page.locator('#purchases')).toBeVisible();
    await expect(page.locator('#suppliers')).toBeHidden();
    await expect(page.locator('#purchaseCart')).toContainText(product);

    await page.locator('[data-purchase-due-days="15"]').click();
    await submitPurchase(page);

    const token = await apiToken(request);
    await expect.poll(async () => Number((await findProduct(request, token, product))?.stock), { timeout: 15_000 }).toBe(3);
    const p = await findProduct(request, token, product);
    expect(Number(p.price), 'le prix de vente saisi à l’achat est enregistré').toBe(5500);
    const s = (await apiGet(request, token, '/pwa/suppliers') as any[]).find((x) => x.name === supplier);
    expect(Number(s.debt), 'dette fournisseur = total à crédit').toBe(12000);
  });

  test('fournisseur et produit existants, achat COMPTANT', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = `Produit existant ${uid()}`;
    const supplier = `Fournisseur existant ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name: product, unit: 'unité', price: 2000, purchase_price: 1500, threshold: 0, stock: 1 });
    const s = await apiPost(request, token, '/pwa/suppliers', { name: supplier, phone: '22968000000' });
    await page.reload();

    await openPurchase(page);
    await page.locator('#purchaseProductSearch').fill(product);
    const value = await page.locator('#purchaseProduct option', { hasText: product }).first().getAttribute('value');
    await page.locator('#purchaseProduct').selectOption(value!);
    await addLine(page, '4', '1500');
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await page.locator('#purchaseSupplier').selectOption(String(s.id));
    await submitPurchase(page);

    await expect.poll(async () => Number((await findProduct(request, token, product)).stock), { timeout: 15_000 }).toBe(5);
    const after = (await apiGet(request, token, '/pwa/suppliers') as any[]).find((x) => x.id === s.id);
    expect(Number(after.debt), 'achat comptant : aucune dette').toBe(0);
  });

  test('achat comptant payé par Mobile Money avec référence de transaction', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = `Produit momo ${uid()}`;
    const supplier = `Fournisseur momo ${uid()}`;
    const ref = `MP${Date.now()}`;
    await apiPost(request, token, '/pwa/products', { name: product, unit: 'unité', price: 3000, purchase_price: 2500, threshold: 0, stock: 0 });
    const s = await apiPost(request, token, '/pwa/suppliers', { name: supplier, phone: '22960000000' });
    await page.reload();

    await openPurchase(page);
    await page.locator('#purchaseProductSearch').fill(product);
    const value = await page.locator('#purchaseProduct option', { hasText: product }).first().getAttribute('value');
    await page.locator('#purchaseProduct').selectOption(value!);
    await addLine(page, '2', '2500');
    await page.locator('#purchasePaymentMode').selectOption('paid');
    await expect(page.locator('#purchasePaymentReferenceField')).toBeHidden(); // espèces par défaut
    await page.locator('#purchasePaymentChannel').selectOption('mobile_money');
    await expect(page.locator('#purchasePaymentReferenceField')).toBeVisible();
    await page.locator('#purchasePaymentReference').fill(ref);
    await page.locator('#purchaseSupplier').selectOption(String(s.id));

    await page.locator('#purchaseSubmitBtn').click();
    const dialog = page.locator('dialog.commercial-confirm');
    await expect(dialog).toContainText('Mobile Money');
    await expect(dialog).toContainText(ref);
    await dialog.getByRole('button', { name: 'Confirmer maintenant' }).click();

    await expect.poll(async () => Number((await findProduct(request, token, product)).stock), { timeout: 15_000 }).toBe(2);
    const purchase = (await apiGet(request, token, '/pwa/purchases') as any[]).find((p) => p.supplier_id === s.id);
    const payments = await apiGet(request, token, `/pwa/purchases/${purchase.id}/payments`) as any[];
    expect(payments).toHaveLength(1);
    expect(payments[0].channel).toBe('mobile_money');
    expect(payments[0].reference).toBe(ref);
    expect(Number(payments[0].amount)).toBe(5000);
  });

  test('saisir le nom d’un fournisseur existant le sélectionne au lieu de créer un doublon', async ({ page, request }) => {
    const token = await apiToken(request);
    const supplier = `Fournisseur unique ${uid()}`;
    await apiPost(request, token, '/pwa/suppliers', { name: supplier, phone: '22969000000' });
    await page.reload();
    await openMore(page, 'purchases');
    await page.locator('#purchasePaymentMode').selectOption('credit');
    await page.locator('#purchaseCreateSupplierBtn').click();
    await page.locator('#purchaseNewSupplierName').fill(`  ${supplier.toUpperCase()} `);
    await page.locator('#purchaseSaveSupplierBtn').click();
    await expect(page.locator('#purchaseSupplier option:checked')).toHaveText(supplier);
    await expect(page.locator('#purchaseValidationMessage')).toContainText('existant');
    const all = (await apiGet(request, token, '/pwa/suppliers') as any[]).filter((x) => x.name.toLowerCase() === supplier.toLowerCase());
    expect(all).toHaveLength(1);
  });

  test('saisir le nom d’un produit existant le sélectionne au lieu de créer un doublon', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = `Produit unique ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name: product, unit: 'unité', price: 900, purchase_price: 600, threshold: 0, stock: 0 });
    await page.reload();
    await openPurchase(page);
    await page.locator('#purchaseProductSearch').fill('zzz-absent');
    await page.locator('#purchaseCreateProductBtn').click();
    await page.locator('#purchaseNewProductName').fill(product);
    await page.locator('#purchaseSaveProductBtn').click();
    await expect(page.locator('#purchaseProduct option:checked')).toContainText(product);
    await expect(page.locator('#purchaseCatalogStatus')).toContainText('déjà au catalogue');
    const all = (await apiGet(request, token, '/pwa/products') as any[]).filter((x) => x.name === product);
    expect(all).toHaveLength(1);
  });

  test('achat à crédit sans fournisseur : bloqué', async ({ page, request }) => {
    const token = await apiToken(request);
    const product = `Sans fournisseur ${uid()}`;
    await apiPost(request, token, '/pwa/products', { name: product, unit: 'unité', price: 900, purchase_price: 600, threshold: 0, stock: 0 });
    await page.reload();
    await openPurchase(page);
    await page.locator('#purchaseProductSearch').fill(product);
    const value = await page.locator('#purchaseProduct option', { hasText: product }).first().getAttribute('value');
    await page.locator('#purchaseProduct').selectOption(value!);
    await addLine(page, '2', '600');
    await page.locator('#purchasePaymentMode').selectOption('credit');
    await page.locator('#purchaseSupplier').selectOption('');
    await expect(page.locator('#purchaseSubmitBtn')).toBeDisabled();
    await expect(page.locator('#purchaseSubmitHint')).toContainText('fournisseur');
    expect(Number((await findProduct(request, token, product)).stock)).toBe(0);
  });
});
