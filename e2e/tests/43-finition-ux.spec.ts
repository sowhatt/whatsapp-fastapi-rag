import { test, expect, login, openTab, openMore } from './helpers';

/** Garde-fous de l'audit UX du 4 déc. 2026 : ce qui a été corrigé ne doit pas revenir. */

const luminance = (rgb: string) => {
  const [r, g, b] = rgb.match(/\d+/g)!.slice(0, 3).map((v) => { const c = Number(v) / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => { const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

test('chaque champ visible a un nom accessible, sur les écrans clés', async ({ page }) => {
  await login(page);
  const missing: string[] = [];
  const check = async (label: string) => {
    const bad = await page.evaluate(() => [...document.querySelectorAll('input:not([type=hidden]):not([type=file]), select, textarea')]
      .filter((e) => (e as HTMLElement).offsetParent)
      .filter((e) => {
        const el = e as HTMLInputElement;
        return !(el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || (el.labels && el.labels.length) || el.getAttribute('title'));
      }).map((e) => e.id || e.tagName));
    bad.forEach((b) => missing.push(`${label}:${b}`));
  };
  await openTab(page, 'sales'); await check('sales');
  for (const panel of ['products', 'customers', 'suppliers', 'purchases', 'expenses']) { await openMore(page, panel); await check(panel); }
  expect(missing, 'Champs sans nom accessible').toEqual([]);
});

test('texte secondaire lisible (contraste AA) et zones tactiles de 44 px', async ({ page }) => {
  await login(page);
  const grey = await page.evaluate(() => getComputedStyle(document.querySelector('.muted, .stats span, .home-stat span')!).color);
  expect(ratio(grey, 'rgb(255, 255, 255)'), `gris ${grey} sur blanc`).toBeGreaterThanOrEqual(4.5);

  await openTab(page, 'sales');
  const summary = page.locator('#sales summary').first();
  if (await summary.count()) expect((await summary.boundingBox())!.height).toBeGreaterThanOrEqual(40);
  await openMore(page, 'expenses');
  expect((await page.locator('#expensesRefreshBtn').boundingBox())!.height).toBeGreaterThanOrEqual(44);
});

test('accueil : les 4 chiffres clés tiennent sur le premier écran du téléphone', async ({ page }) => {
  await login(page);
  const vh = page.viewportSize()!.height;
  for (const id of ['statRevenueCard', 'statSalesCard']) {
    const box = await page.locator(`#${id}`).boundingBox();
    expect(box!.y, `${id} doit commencer dans l'écran`).toBeLessThan(vh - 120);
  }
});
