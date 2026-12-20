import { test, expect, login, openTab, openMore } from './helpers';
test.use({ viewport: { width: 393, height: 727 } });
test('aucun champ visible < 16px (pas de zoom iOS)', async ({ page }) => {
  await login(page);
  const small = async () => page.evaluate(() => {
    const out: string[] = [];
    document.querySelectorAll('input,select,textarea').forEach((el: any) => {
      const b = el.getBoundingClientRect(); const cs = getComputedStyle(el);
      if (!b.width || !b.height || cs.visibility === 'hidden' || ['hidden', 'checkbox', 'radio', 'range', 'file'].includes(el.type)) return;
      if (parseFloat(cs.fontSize) < 16) out.push(`${el.tagName}#${el.id || el.name} ${cs.fontSize}`);
    });
    return out;
  });
  expect(await small(), 'accueil').toEqual([]);
  await openTab(page, 'sales'); expect(await small(), 'vente').toEqual([]);
  await openMore(page, 'products'); expect(await small(), 'produits').toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
