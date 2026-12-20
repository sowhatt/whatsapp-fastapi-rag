import { test, expect, login, openTab, apiToken, apiGet, uid, SELLER } from './helpers';

/** Écran Équipe : le propriétaire invite par lien, l'employé choisit son mot de passe. */

test.describe.configure({ mode: 'serial' });

test('équipe : invitation par lien, activation, connexion, limite visible', async ({ page, request }) => {
  await login(page);
  await openTab(page, 'more');
  await page.locator('#moreStaff').click();
  await expect(page.locator('#staff')).toBeVisible();
  await expect(page.locator('#staffSummary')).toContainText('Formule');
  await expect(page.locator('#staffList')).toContainText('Propriétaire');

  const phone = `2299${Math.floor(1e7 + Math.random() * 8e7)}`;
  const name = `Awa ${uid()}`;
  await page.locator('#staffName').fill(name);
  await page.locator('#staffPhone').fill(phone);
  await page.locator('#staffRole').selectOption('SELLER');
  await page.locator('#staffInviteBtn').click();

  await expect(page.locator('#staffLinkBox')).toBeVisible();
  const wa = await page.locator('#staffLinkWhatsapp').getAttribute('href');
  expect(wa).toContain(`https://wa.me/${phone}`);
  const copied = decodeURIComponent(wa!.split('text=')[1]);
  const token = copied.split('#token=')[1].split(/\s/)[0];
  expect(token.length).toBeGreaterThan(20);
  await expect(page.locator('#staffList')).toContainText('Invitation envoyée');

  // L'employé ouvre le lien et choisit son mot de passe.
  const act = await request.post('/auth/activate', { data: { token, password: 'MotDePasse2026!' } });
  expect(act.status()).toBe(200);
  const login2 = await request.post('/auth/login', { data: { whatsapp_number: phone, password: 'MotDePasse2026!' } });
  expect(login2.status()).toBe(200);
  expect((await login2.json()).merchant.role).toBe('SELLER');

  // Le vendeur ne voit pas l'écran Équipe.
  const sellerTok = await apiToken(request, SELLER);
  const noAccess = await request.post('/pwa/staff/invitations', {
    headers: { Authorization: `Bearer ${sellerTok}` },
    data: { full_name: 'X', phone_number: '22990009999', role: 'SELLER' },
  });
  expect(noAccess.status()).toBe(403);

  // Nettoyage : suspension du membre créé (libère la place).
  const owner = await apiToken(request);
  const rows = await apiGet(request, owner, '/pwa/staff');
  const created = rows.find((m: any) => m.full_name === name);
  await request.post(`/pwa/staff/${created.id}/suspend`, { headers: { Authorization: `Bearer ${owner}` } });
});
