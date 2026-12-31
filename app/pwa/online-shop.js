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

  // Métier de service : la page sert à réserver, pas à commander. Mêmes écrans, autres mots.
  const WORDS = {
    goods: { title: 'Ma boutique en ligne', info: 'Vos produits et commandes sur internet', open: 'Ouvrez votre boutique en ligne',
      text: 'Vos clients voient vos produits et commandent depuis leur téléphone. Vous choisissez les produits à montrer.',
      note: 'La page est visible dès l’ouverture par ceux qui ont l’adresse, sans aucun produit tant que vous n’en publiez pas.',
      create: 'Ouvrir ma boutique en ligne', manage: 'Gérer mes produits et commandes' },
    services: { title: 'Ma page en ligne', info: 'Vos clients réservent et demandent un devis', open: 'Ouvrez votre page en ligne',
      text: 'Vos clients voient vos services, vos prix et vos créneaux libres. Ils réservent ou demandent un devis depuis leur téléphone, et vous confirmez.',
      note: 'La page est visible dès l’ouverture par ceux qui ont l’adresse, avec vos services, leurs prix et les horaires de votre agenda : vérifiez-les d’abord. Les noms de vos clients n’y sont jamais montrés.',
      create: 'Ouvrir ma page en ligne', manage: 'Gérer ma page' },
  };
  function words() {
    const w = WORDS[window.whatzabiServices?.active() ? 'services' : 'goods'];
    item.querySelector('strong').textContent = w.title;
    item.querySelector('small').textContent = w.info;
    for (const [id, text] of [['Title', w.title], ['NewTitle', w.open], ['NewText', w.text], ['NewNote', w.note], ['Create', w.create], ['Manage', w.manage]]) $('onlineShop' + id).textContent = text;
  }
  window.addEventListener('whatzabi:trade', words);

  function render() {
    words();
    window.dispatchEvent(new Event('whatzabi:online'));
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
    $('onlineShopView').hidden = !shop.is_active || !/^https?:\/\//.test(shop.public_url || '');
    if (!$('onlineShopView').hidden) $('onlineShopView').href = shop.public_url;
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

  /** `product` : ouvre directement la fiche de ce produit ou service, pour y mettre sa photo. */
  async function enter(create, product = null) {
    if (busy) return;
    busy = true;
    const buttons = [$('onlineShopCreate'), $('onlineShopManage')];
    buttons.forEach((button) => { button.disabled = true; });
    say(create ? 'Ouverture de votre boutique…' : 'Connexion à votre boutique…');
    // Dans un navigateur, un nouvel onglet garde la caisse ouverte. Il doit s'ouvrir pendant l'appui.
    const tab = standalone ? null : window.open('', '_blank');
    try {
      const { login_url: login } = await api('/pwa/online-shop/access', { method: 'POST', body: JSON.stringify({ create }) });
      const url = product ? `${login}&produit=${product}` : login;
      say('');
      if (tab) { tab.opener = null; tab.location.replace(url); } else window.location.assign(url);
      if (create) void load({ silent: true });
    } catch (error) {
      tab?.close();
      if (product) toast(offline(error) ? 'Pas de réseau. Réessayez avec une connexion.' : error.message);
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
  window.whatzabiOnlineShop = {
    photo(product) {
      if (shop?.exists) return void enter(false, product);
      showTab('onlineShop');
      toast('Ouvrez d’abord votre page : c’est là que vos clients voient les photos.');
    },
    available: () => key() === account && Boolean(shop?.available), check: () => { if (key() !== account || !shop) void load({ silent: true }); } };
})();
