(() => {
  // « Ma boutique en ligne » : le propriétaire ouvre et gère sa boutique sans attendre de lien.
  if (!$('onlineShop') || !$('moreOnlineShop')) return;
  const item = $('moreOnlineShop');
  const standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  let shop = null;
  let account = '';
  let sequence = 0;
  let busy = false;

  const key = () => `${state.merchant?.id ?? state.merchant?.merchant_id ?? ''}:${state.merchant?.user_id ?? ''}:${state.merchant?.role ?? ''}`;
  const isOwner = () => can('online.manage');
  const say = (text) => { $('onlineShopStatus').textContent = text || ''; };
  const offline = (error) => error?.isNetworkError || !navigator.onLine;

  function render() {
    const ready = Boolean(shop?.available);
    $('onlineShopNew').hidden = !ready || shop.exists;
    $('onlineShopReady').hidden = !ready || !shop.exists;
    if (!ready) return;
    const address = String(shop.public_url || '').replace(/^https?:\/\//, '');
    $('onlineShopNewName').textContent = shop.display_name || '';
    $('onlineShopNewAddress').textContent = address;
    $('onlineShopName').textContent = shop.display_name || '';
    $('onlineShopAddress').textContent = address;
    $('onlineShopState').textContent = shop.is_active ? 'En ligne' : 'Hors ligne';
    $('onlineShopState').classList.toggle('off', !shop.is_active);
    $('onlineShopShare').hidden = !shop.is_active;
    $('onlineShopOffline').hidden = shop.is_active;
  }

  async function load({ silent = false } = {}) {
    if (key() !== account) { account = key(); shop = null; item.hidden = true; render(); }
    if (!isOwner()) return;
    const current = ++sequence;
    if (!silent) say(shop ? '' : 'Chargement…');
    try {
      const result = await api('/pwa/online-shop');
      if (current !== sequence || key() !== account) return;
      shop = result;
      item.hidden = !shop.available;
      say('');
      render();
    } catch (error) {
      if (current !== sequence || silent) return;
      say(offline(error) ? 'Pas de réseau. Votre boutique en ligne s’ouvre avec une connexion.' : error.message);
    }
  }

  async function enter(create) {
    if (busy) return;
    busy = true;
    const buttons = [$('onlineShopCreate'), $('onlineShopManage')];
    buttons.forEach((button) => { button.disabled = true; });
    say(create ? 'Ouverture de votre boutique…' : 'Connexion à votre boutique…');
    // Dans un navigateur, un nouvel onglet garde la caisse ouverte. Il doit s'ouvrir pendant l'appui.
    const tab = standalone ? null : window.open('', '_blank');
    try {
      const { login_url: url } = await api('/pwa/online-shop/access', { method: 'POST', body: JSON.stringify({ create }) });
      say('');
      if (tab) { tab.opener = null; tab.location.replace(url); } else window.location.assign(url);
      if (create) void load({ silent: true });
    } catch (error) {
      tab?.close();
      say(offline(error) ? 'Pas de réseau. Réessayez avec une connexion.' : error.message);
    } finally {
      busy = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  $('onlineShopCreate').addEventListener('click', () => { void enter(true); });
  $('onlineShopManage').addEventListener('click', () => { void enter(false); });
  $('onlineShopShare').addEventListener('click', async () => {
    const url = shop?.public_url;
    if (!url) return;
    if (navigator.share) {
      try { await navigator.share({ title: shop.display_name || '', url }); return; }
      catch (error) { if (error?.name === 'AbortError') return; }
    }
    try { await navigator.clipboard.writeText(url); toast('Adresse copiée'); }
    catch (error) { toast('Copie impossible : notez l’adresse affichée'); }
  });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'onlineShop') void load();
    else if (name === 'more') void load({ silent: true });
  };
})();
