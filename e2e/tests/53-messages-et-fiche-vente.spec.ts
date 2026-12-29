import { test, expect, login, openTab, openMore, uid, apiToken, apiPost } from './helpers';

const shot = (name: string) => process.env.CAPTURES ? { path: `${process.env.CAPTURES}/${name}.png` } : {};

test('fiche d’une vente sans réseau : reçu et annulation annoncés indisponibles, puis de retour', async ({ page, context, request }) => {
  const token = await apiToken(request);
  const p = await apiPost(request, token, '/pwa/products', { name: `Fiche ${uid()}`, unit: 'unité', price: 500, purchase_price: 300, threshold: 0, stock: 5 });
  await apiPost(request, token, '/pwa/sales', { items: [{ product_id: p.id, quantity: 1 }], paid_amount: 500, payment_channel: 'cash' });
  await login(page);
  await openTab(page, 'sales');
  await page.locator('#saleList [data-sale-actions]').first().click();
  await expect(page.locator('#saleReceiptBtn')).toBeEnabled();
  await expect(page.locator('#saleActionSheet')).not.toContainText('module réglementaire');

  // Croix : visible (contraste) et centrée.
  const cross = await page.locator('#saleActionCloseBtn').evaluate((b) => {
    const s = getComputedStyle(b);
    const range = document.createRange(); range.selectNodeContents(b);
    const t = range.getBoundingClientRect(), r = b.getBoundingClientRect();
    return { color: s.color, dx: Math.abs((t.left + t.right) / 2 - (r.left + r.right) / 2), dy: Math.abs((t.top + t.bottom) / 2 - (r.top + r.bottom) / 2) };
  });
  expect(cross.color).toBe('rgb(23, 48, 45)');
  expect(cross.dx).toBeLessThan(1.5);
  expect(cross.dy).toBeLessThan(1.5);

  await context.setOffline(true);
  await expect(page.locator('#saleActionOffline')).toBeVisible();
  await expect(page.locator('#saleReceiptBtn')).toBeDisabled();
  await expect(page.locator('#saleCancelBtn')).toBeDisabled();
  await page.screenshot(shot('6-fiche-sans-reseau'));
  await context.setOffline(false);
  await expect(page.locator('#saleReceiptBtn')).toBeEnabled();
  await page.locator('#saleActionCloseBtn').click();
  await expect(page.locator('#saleActionSheet')).toBeHidden();
});

test('un échec réseau est dit en français et devant la fenêtre ouverte', async ({ page, request }) => {
  const token = await apiToken(request);
  const p = await apiPost(request, token, '/pwa/products', { name: `Message ${uid()}`, unit: 'sac', price: 5000, purchase_price: 3000, threshold: 0, stock: 5 });
  await login(page);
  await openMore(page, 'products');
  await page.locator('#productSearch').fill(p.name);
  await page.locator(`[data-retail-product="${p.id}"]`).click();
  await page.locator('.retail-dialog [name=units]').fill('50');
  await page.locator('.retail-dialog [name=price]').fill('120');
  await page.route('**/pwa/products/*/detail', (route) => route.abort());
  await page.locator('.retail-dialog').getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.locator('#toast')).toContainText('Pas de réseau');
  expect(await page.locator('#toast').evaluate((t) => t.matches(':popover-open'))).toBe(true);
  await page.screenshot(shot('7-message-devant'));
});
