// Démarrage guidé : une carte « Démarrer » sur l'Accueil (4 étapes, fermable) et
// le type d'activité qui adapte catégories suggérées, unité par défaut et vocabulaire.
(() => {
  const TYPES = [
    ['hairdressing', '💇', 'Coiffure'],
    ['tailoring', '🧵', 'Couture'],
    ['plumbing', '🔧', 'Plomberie'],
    ['other_service', '🧰', 'Autre service'],
    ['fashion', '👗', 'Mode / Vêtements'],
    ['grocery', '🛒', 'Alimentation / Supérette'],
    ['restaurant_bar', '🍻', 'Restaurant / Bar'],
    ['pharmacy', '💊', 'Pharmacie / Parapharmacie'],
    ['beauty', '💄', 'Beauté / Cosmétiques'],
    ['hardware', '🔩', 'Quincaillerie'],
    ['electronics', '📱', 'Électronique'],
    ['general_retail', '🏪', 'Commerce général'],
    ['other', '✨', 'Autre'],
  ];
  const PRESETS = {
    hairdressing: { unit: 'pièce', products: 'Services, produits', cats: ['Tresses', 'Coupes', 'Soins', 'Mèches', 'Produits de beauté'] },
    tailoring: { unit: 'pièce', products: 'Services, produits', cats: ['Sur mesure', 'Retouches', 'Tissus', 'Mercerie'] },
    plumbing: { unit: 'pièce', products: 'Services, produits', cats: ['Dépannage', 'Installation', 'Pièces'] },
    other_service: { unit: 'pièce', products: 'Services, produits', cats: [] },
    fashion: { unit: 'pièce', products: 'Articles', cats: ['Femme', 'Homme', 'Garçon', 'Fille', 'Accessoires', 'Chaussures'] },
    grocery: { unit: 'unité', products: 'Produits', cats: ['Boissons', 'Épicerie', 'Produits frais', 'Hygiène', 'Ménage'] },
    restaurant_bar: { unit: 'bouteille', products: 'Produits', cats: ['Boissons', 'Bières', 'Plats', 'Snacks'] },
    pharmacy: { unit: 'boîte', products: 'Médicaments', cats: ['Médicaments', 'Parapharmacie', 'Hygiène', 'Matériel médical'] },
    beauty: { unit: 'pièce', products: 'Articles', cats: ['Soins', 'Maquillage', 'Parfums', 'Cheveux', 'Accessoires'] },
    hardware: { unit: 'pièce', products: 'Articles', cats: ['Outillage', 'Plomberie', 'Électricité', 'Peinture', 'Quincaillerie'] },
    electronics: { unit: 'pièce', products: 'Articles', cats: ['Téléphones', 'Accessoires', 'Audio', 'Informatique'] },
    general_retail: { unit: 'unité', products: 'Produits', cats: ['Alimentation', 'Boissons', 'Hygiène', 'Divers'] },
    other: { unit: 'unité', products: 'Produits', cats: [] },
  };

  const store = (name) => `whatzabi:onboarding:v1:${state.merchant?.id || 0}:${name}`;
  const read = (name) => { try { return localStorage.getItem(store(name)); } catch { return null; } };
  const write = (name, value) => { try { localStorage.setItem(store(name), value); } catch {} };

  let currentType = 'general_retail';
  let loadedFor = '';

  function apply(type) {
    currentType = PRESETS[type] ? type : 'general_retail';
    const preset = PRESETS[currentType];
    window.whatzabiBusiness = { type: currentType, unit: preset.unit, products: preset.products };
    const title = document.querySelector('#moreProducts strong');
    if (title) title.textContent = `${preset.products} & stock`;
    // Formulaire « Ajouter un produit » encore vierge : on y met l'unité du métier.
    void window.whatzabiServices?.load(true);
    const unit = document.getElementById('productUnit');
    const name = document.getElementById('productName');
    if (unit && name && !name.value && typeof editingProductId !== 'undefined' && !editingProductId) unit.value = preset.unit;
  }

  async function loadType() {
    const scope = String(state.merchant?.id || '') + ':' + String(state.merchant?.shop_id || '');
    if (!state.merchant?.id || loadedFor === scope) return;
    loadedFor = scope;
    try {
      const data = await api('/pwa/settings/commerce');
      apply(data.business_type || 'general_retail');
      render();
    } catch { apply('general_retail'); }
  }

  async function saveType(type) {
    const cur = await api('/pwa/settings/commerce');
    await api('/pwa/settings/commerce', {
      method: 'PATCH',
      body: JSON.stringify({
        business_timezone: cur.business_timezone || null,
        shop_name: cur.shop_name || cur.active_shop_name || 'Mon commerce',
        business_type: type,
        country_code: cur.country_code || null,
        active_shop_address: cur.active_shop_address || null,
      }),
    });
    write('type', '1');
    apply(type);
  }

  // Déjà choisi sur un autre appareil ou dans les paramètres : ne pas le redemander ici,
  // un seul toucher changerait le métier de toute la boutique.
  const chosen = () => read('type') === '1' || currentType !== 'general_retail';

  function closeSheet() { document.getElementById('onboardingSheet')?.remove(); }

  function openSheet(html) {
    closeSheet();
    const box = document.createElement('div');
    box.id = 'onboardingSheet';
    box.className = 'catalog-sheet';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.innerHTML = `<div class="catalog-sheet-card">${html}</div>`;
    document.body.appendChild(box);
    box.querySelector('button, input')?.focus();
    return box;
  }

  function openTypeSheet() {
    const box = openSheet(`
      <div class="catalog-sheet-head"><div><h2>Quel est votre commerce ?</h2>
      <p class="muted">Whatzabi s'adapte : catégories, unités et vocabulaire.</p></div>
      <button type="button" class="ghost" data-onb-close aria-label="Fermer">✕</button></div>
      <div class="onb-types">${TYPES.map(([key, icon, label]) => `
        <button type="button" class="onb-type${key === currentType && chosen() ? ' active' : ''}" data-onb-type="${key}">
          <span aria-hidden="true">${icon}</span><strong>${esc(label)}</strong></button>`).join('')}</div>`);
    box.addEventListener('click', async (event) => {
      if (event.target === box || event.target.closest('[data-onb-close]')) return closeSheet();
      const pick = event.target.closest('[data-onb-type]');
      if (!pick) return;
      pick.disabled = true;
      try {
        await saveType(pick.dataset.onbType);
        closeSheet();
        render();
        if (PRESETS[currentType].cats.length && can('product.create')) openCategorySheet();
      } catch (error) {
        pick.disabled = false;
        toast(error?.message || 'Impossible d’enregistrer ce choix.');
      }
    });
  }

  function openCategorySheet() {
    const wanted = PRESETS[currentType].cats;
    const have = new Set((state.categories || []).map((c) => window.whatzabiCategories.norm(c.name)));
    const todo = wanted.filter((name) => !have.has(window.whatzabiCategories.norm(name)));
    if (!todo.length) { toast('Vos catégories sont déjà en place.'); return; }
    const box = openSheet(`
      <div class="catalog-sheet-head"><div><h2>Vos catégories</h2>
      <p class="muted">Décochez celles dont vous n'avez pas besoin. Vous pourrez en ajouter à tout moment.</p></div>
      <button type="button" class="ghost" data-onb-close aria-label="Fermer">✕</button></div>
      <div class="onb-cats">${todo.map((name) => `
        <label class="onb-cat"><input type="checkbox" checked value="${esc(name)}"><span>${esc(name)}</span></label>`).join('')}</div>
      <div class="onb-actions"><button type="button" id="onbCatsCreate">Créer ces catégories</button>
      <button type="button" class="ghost" data-onb-close>Plus tard</button></div>`);
    box.addEventListener('click', async (event) => {
      if (event.target === box || event.target.closest('[data-onb-close]')) return closeSheet();
      if (!event.target.closest('#onbCatsCreate')) return;
      const names = [...box.querySelectorAll('input:checked')].map((i) => i.value);
      if (!names.length) return closeSheet();
      event.target.disabled = true;
      try {
        for (const name of names) await window.whatzabiCategories.ensure(name);
        closeSheet();
        render();
        toast(`${names.length} catégorie${names.length > 1 ? 's' : ''} créée${names.length > 1 ? 's' : ''}.`);
      } catch (error) {
        event.target.disabled = false;
        toast(error?.message || 'Impossible de créer les catégories.');
      }
    });
  }

  function steps() {
    const products = Array.isArray(state.products) ? state.products : [];
    return [
      { key: 'type', label: 'Choisir mon activité', done: chosen(), run: openTypeSheet },
      { key: 'cats', label: 'Mes catégories', done: (state.categories || []).length > 0,
        run: () => (chosen() ? openCategorySheet() : openTypeSheet()) },
      { key: 'products', label: window.whatzabiServices?.active() ? 'Ajouter mes services' : 'Ajouter mes produits', done: products.length > 0,
        run: () => document.querySelector('[data-open-tab="products"]')?.click() },
      { key: 'push', label: 'Activer le bilan de 19h',
        done: typeof Notification !== 'undefined' && Notification.permission === 'granted',
        run: () => document.getElementById('morePush')?.click() },
    ];
  }

  function render() {
    const host = document.getElementById('onboardingCard');
    if (!host) return;
    void loadType();
    const list = steps();
    const pending = list.filter((s) => !s.done);
    const visible = state.merchant && can('settings.update') && read('dismissed') !== '1' && pending.length > 0;
    host.hidden = !visible;
    if (!visible) { host.replaceChildren(); return; }
    const done = list.length - pending.length;
    host.innerHTML = `
      <div class="onb-head"><div><strong>Démarrer avec Whatzabi</strong>
      <small>${done}/${list.length} étapes</small></div>
      <button type="button" class="text-action" data-onb-dismiss>Masquer</button></div>
      <div class="onb-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${list.length}" aria-valuenow="${done}" aria-label="Progression du démarrage"><span style="width:${Math.round((done / list.length) * 100)}%"></span></div>
      <div class="onb-steps">${list.map((s) => `
        <button type="button" class="onb-step${s.done ? ' done' : ''}" data-onb-step="${s.key}">
          <span class="onb-mark" aria-hidden="true">${s.done ? '✓' : ''}</span><span>${esc(s.label)}</span><span aria-hidden="true">›</span>
        </button>`).join('')}</div>`;
  }

  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-onb-dismiss]')) { write('dismissed', '1'); render(); return; }
    const stepButton = event.target.closest('[data-onb-step]');
    if (stepButton) steps().find((s) => s.key === stepButton.dataset.onbStep)?.run();
  });

  window.addEventListener('whatzabi:trade', render);
  window.whatzabiOnboarding = { render, apply, openTypeSheet, openCategorySheet };
  render();
})();
