// Vente au détail : un sac vendu aussi au kilo et au demi-kilo, sur le même stock.
(() => {
  const allowed = () => can('product.create') && can('product.price');
  const parentOf = (p) => (p.detail_parent_id ? productById(p.detail_parent_id) : null);
  const childrenOf = (p) => (state.products || []).filter((c) => Number(c.detail_parent_id) === Number(p.id));
  const isHalf = (p) => /^demi-/.test(p.unit || '');

  function meta(product) {
    const parent = parentOf(product);
    return parent
      ? `<br>Détail de ${esc(parent.name)} : 1 ${esc(parent.unit)} = ${Number(product.detail_units)} ${esc(product.unit)}`
      : '';
  }
  function button(product) {
    if (!allowed()) return '';
    return `<button type="button" class="ghost product-stock-action product-retail-action" data-retail-product="${product.id}">${
      parentOf(product) || childrenOf(product).length ? 'Vente au détail' : 'Vendre au détail'}</button>`;
  }

  let dialog = null;
  const field = (name) => dialog.querySelector(`[name="${name}"]`);
  function close() { dialog?.close(); dialog?.remove(); dialog = null; }

  function open(id) {
    const product = productById(id);
    if (!product) return;
    close();
    dialog = document.createElement('dialog');
    dialog.className = 'commercial-confirm retail-dialog';
    dialog.setAttribute('aria-labelledby', 'retailTitle');
    dialog.addEventListener('cancel', (e) => { e.preventDefault(); close(); });
    document.body.append(dialog);
    const parent = parentOf(product);
    if (parent) manage(product, parent); else create(product);
    dialog.showModal();
  }

  // ---- Relier un sac à son kilo ----
  function create(product) {
    const existing = childrenOf(product);
    const linkable = (state.products || []).filter((p) => p.id !== product.id && !p.detail_parent_id);
    dialog.innerHTML = `
      <h2 id="retailTitle">Vendre ${esc(product.name)} au détail</h2>
      ${existing.length ? `<p class="muted">Déjà vendu aussi en : ${existing.map((c) => esc(c.unit)).join(', ')}.</p>` : ''}
      <p class="muted small">Le stock reste commun. Quand il n’y a plus assez de détail ouvert, Whatzabi ouvre un ${esc(product.unit)} tout seul au moment de la vente.</p>
      <form class="retail-form">
        <label>Vendre aussi en
          <select name="unit">${['kg', 'litre', 'mètre', 'pièce', 'paquet', 'bouteille', 'sachet', 'boîte']
            .filter((u) => u !== String(product.unit).toLowerCase()).map((u) => `<option>${u}</option>`).join('')}
            <option value="">Autre unité…</option></select></label>
        <label data-other hidden>Nom de l’unité <input name="other" maxlength="24" autocomplete="off" placeholder="Ex. bol"></label>
        <label><span data-units-label></span><input name="units" type="number" inputmode="numeric" min="2" max="100000" step="1" required placeholder="Ex. 50"></label>
        <label><span data-price-label></span><input name="price" type="number" inputmode="numeric" min="1" step="1" required></label>
        <label class="retail-check"><input name="half" type="checkbox"> <span data-half-label></span></label>
        <label data-half-field hidden><span data-half-price-label></span><input name="halfPrice" type="number" inputmode="numeric" min="1" step="1"></label>
        <p class="retail-preview" role="status"></p>
        <details><summary>J’ai déjà une fiche pour ce détail</summary>
          <label>Fiche à relier <select name="existing"><option value="">Non, créer une nouvelle fiche</option>${
            linkable.map((p) => `<option value="${p.id}">${esc(p.name)} (${esc(p.unit)})</option>`).join('')}</select></label>
          <p class="muted small">Son stock et ses ventes passées ne changent pas. Seul son prix devient celui écrit ci-dessus.</p>
        </details>
        <button type="button" data-retail-close>Annuler</button>
        <button type="submit" class="primary">Enregistrer</button>
      </form>`;
    const unit = () => {
      const linked = productById(field('existing').value);
      return linked ? linked.unit : (field('unit').value || field('other').value.trim());
    };
    const sync = () => {
      const u = unit() || 'unité', linked = !!field('existing').value;
      field('unit').disabled = linked;
      const other = !linked && !field('unit').value;
      dialog.querySelector('[data-other]').hidden = !other;
      field('other').required = other;
      dialog.querySelector('[data-units-label]').textContent = `Combien de ${u} dans un ${product.unit} ?`;
      dialog.querySelector('[data-price-label]').textContent = `Prix de vente : 1 ${u} (FCFA)`.replace('FCFA', fmt(0).replace(/^[\d\s,.]+/, ''));
      dialog.querySelector('[data-half-label]').textContent = `Vendre aussi au demi-${u}`;
      dialog.querySelector('[data-half-price-label]').textContent = `Prix de vente : 1 demi-${u}`;
      dialog.querySelector('[data-half-field]').hidden = !field('half').checked;
      field('halfPrice').required = field('half').checked;
      const units = Number(field('units').value), price = Number(field('price').value);
      dialog.querySelector('.retail-preview').textContent = units > 1 && price > 0
        ? `Un ${product.unit} vendu au détail rapporte ${fmt(units * price)}, contre ${fmt(product.price)} vendu entier.` : '';
    };
    const form = dialog.querySelector('form');
    form.addEventListener('input', sync);
    form.addEventListener('change', sync);
    sync();
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      void send(form, `/pwa/products/${product.id}/detail`, 'POST', {
        unit: unit(),
        units_per_parent: Number(field('units').value),
        price: Number(field('price').value),
        half_price: field('half').checked ? Number(field('halfPrice').value) : null,
        existing_product_id: Number(field('existing').value) || null,
      }, `${product.name} se vend maintenant aussi en ${unit()}.`);
    });
  }

  // ---- Fiche déjà reliée : contenance, ouverture, séparation ----
  function manage(product, parent) {
    const canHalf = !isHalf(product) && !childrenOf(product).length;
    dialog.innerHTML = `
      <h2 id="retailTitle">${esc(product.name)}</h2>
      <p>${esc(stockText(product))}</p>
      <form class="retail-form" data-kind="units">
        <label>1 ${esc(parent.unit)} contient combien de ${esc(product.unit)} ?
          <input name="units" type="number" inputmode="numeric" min="2" max="100000" step="1" required value="${Number(product.detail_units)}"></label>
        <p class="muted small">Vaut pour les prochaines ouvertures. Le détail déjà ouvert ne change pas.</p>
        <button type="submit">Enregistrer la contenance</button>
      </form>
      ${canHalf ? `<form class="retail-form" data-kind="half">
        <label>Vendre aussi au demi-${esc(product.unit)}, au prix de
          <input name="halfPrice" type="number" inputmode="numeric" min="1" step="1" required></label>
        <button type="submit">Ajouter le demi-${esc(product.unit)}</button>
      </form>` : ''}
      <p class="muted small">Pour compter le stock : compte les ${esc(parent.unit)} fermés sur leur fiche, et ici seulement ce qui est déjà ouvert.</p>
      ${can('stock.adjust') ? `<button type="button" data-retail-open>Ouvrir un ${esc(parent.unit)} maintenant</button>` : ''}
      <button type="button" data-retail-unlink>Séparer du ${esc(parent.unit)}</button>
      <button type="button" data-retail-close>Fermer</button>`;
    const base = `/pwa/products/${product.id}/detail`;
    dialog.querySelector('[data-kind="units"]').addEventListener('submit', (event) => {
      event.preventDefault();
      void send(event.target, base, 'PATCH', { units_per_parent: Number(field('units').value) }, 'Contenance enregistrée.');
    });
    dialog.querySelector('[data-kind="half"]')?.addEventListener('submit', (event) => {
      event.preventDefault();
      void send(event.target, base, 'POST',
        { unit: `demi-${product.unit}`, units_per_parent: 2, price: Number(field('halfPrice').value) },
        `Le demi-${product.unit} est ajouté.`);
    });
    dialog.querySelector('[data-retail-open]')?.addEventListener('click', () =>
      void send(dialog, `${base}/open`, 'POST', { count: 1 }, `Un ${parent.unit} ouvert.`));
    const unlink = dialog.querySelector('[data-retail-unlink]');
    unlink.addEventListener('click', () => {
      if (!unlink.dataset.sure) {
        unlink.dataset.sure = '1';
        unlink.textContent = `Confirmer : ne plus ouvrir de ${parent.unit} pour ce produit`;
        return;
      }
      void send(dialog, base, 'DELETE', null, 'Produits séparés. Stocks et ventes conservés.');
    });
  }

  async function send(scope, path, method, body, done) {
    const buttons = [...scope.querySelectorAll('button')];
    buttons.forEach((b) => { b.disabled = true; });
    try {
      await api(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
      close();
      await refresh();
      toast(done);
    } catch (error) {
      buttons.forEach((b) => { b.disabled = false; });
      toast(error?.message || 'Enregistrement impossible pour le moment.');
    }
  }

  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-retail-product]');
    if (trigger) return open(trigger.dataset.retailProduct);
    if (event.target.closest('[data-retail-close]')) close();
  });

  window.whatzabiRetail = { meta, button };
})();
