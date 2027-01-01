// Métiers de service : le métier choisi dans les paramètres fait apparaître ses champs.
// La liste des métiers et de leurs champs vient du serveur (app/services/trades.py).
(() => {
  let desk = null;
  let loading = null;
  let mode = 'service';
  let editing = null;
  let drawnTrade = null;
  let shownTrade;
  let readAt = 0;
  let supplies = [];

  const active = () => Boolean(desk?.is_service_trade);
  const trade = (key) => desk?.trades?.[key || desk.trade] || desk?.trades?.other_service;
  const priced = () => can('product.create') && can('product.price');
  const round = (amount, count) => Math.floor((2 * amount + count) / (2 * count));
  const number = (value) => Math.max(0, Math.round(Number(String(value ?? '').replace(',', '.')) || 0));

  function duration(minutes) {
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return h ? `${h} h${m ? ' ' + String(m).padStart(2, '0') : ''}` : `${m} min`;
  }

  /** Le métier a pu changer sur un autre téléphone : l'accueil revérifie, sans redessiner pour rien. */
  async function check() {
    if (!desk || Date.now() - readAt < 20000) return load();
    try {
      const fresh = await api('/pwa/service-desk'), changed = fresh.trade !== desk.trade;
      desk = fresh;
      readAt = Date.now();
      if (changed) redraw();
    } catch { /* hors ligne : le dernier métier connu reste */ }
    return desk;
  }

  async function load(force = false) {
    if (!state.merchant?.id || !can('product.read')) return null;
    if (loading) { await loading; if (!force) return desk; }
    if (desk && !force) return desk;
    loading = api('/pwa/service-desk').then((data) => { desk = data; readAt = Date.now(); }).catch(() => {}).finally(() => { loading = null; });
    await loading;
    redraw();
    return desk;
  }

  /** Affiche ou retire tout ce qui ne concerne que les métiers de service. */
  function paint() {
    const on = active();
    $('moreAgenda').hidden = !(on && can('sale.create'));
    $('moreQuotes').hidden = !(on && can('sale.price_override'));
    const form = on && priced();
    $('serviceSwitch').hidden = !form;
    $('serviceCard').hidden = !(form && mode === 'service');
    $('productCreateCard').classList.toggle('desk-off', form && mode === 'service');
    document.querySelectorAll('[data-service-mode]').forEach((button) =>
      button.setAttribute('aria-pressed', String(button.dataset.serviceMode === mode)));
    // Métier changé : la fiche suit.
    if (form && mode === 'service' && (!$('serviceForm') || drawnTrade !== desk.trade)) drawForm();
    stockBlocks();
    $('moreServicesApp').hidden = !on || document.body.dataset.app === 'services';
    window.dispatchEvent(new Event('whatzabi:trade'));
  }

  /** Aucun produit : les blocs de stock et de codes-barres n'ont rien à montrer. */
  function stockBlocks() {
    $('products').classList.toggle('only-services', active() && !(state.products || []).some((p) => !p.service));
    $('productSearchTitle').textContent = active() ? 'Rechercher un service ou un produit' : 'Rechercher dans le stock';
  }

  /** Appelé chaque fois que la liste du catalogue est dessinée. */
  function catalogDrawn() { shownTrade = desk?.trade; stockBlocks(); }
  /** Le catalogue dit le lieu et les boutons avec les mots du métier : il est redessiné quand le métier change. */
  function redraw() {
    if (desk && state.products?.length && shownTrade !== desk.trade) window.render();
    else paint();
    explainTrade();
  }

  function setMode(next) {
    if (mode === next) return;
    mode = next;
    paint();
  }

  /** Dans les paramètres : ce que le métier choisi va changer. */
  function explainTrade() {
    const help = $('settingsTradeHelp');
    if (!help || !desk) return;
    const chosen = desk.trades[$('settingsBusinessType').value];
    if (!chosen) { help.textContent = 'Whatzabi adapte ses écrans à votre activité.'; return; }
    const fields = chosen.service_fields.map((f) => f.label.toLowerCase().replace(/ \?$/, ''));
    help.textContent = `Vos services auront une durée, un lieu${fields.length ? ', ' + fields.join(', ') : ''} et un coût calculé avec votre temps. L’agenda et les devis apparaissent dans « Plus ». Vous pouvez aussi vendre des produits.${document.body.dataset.app === 'services' ? '' : ' « Ouvrir Whatzabi Service », dans « Plus », montre l’écran fait pour votre métier.'}`;
  }

  // ---------- Champs générés ----------

  function fieldHtml(field, value = '') {
    const id = `f_${field.key}`;
    const label = esc(field.label) + (field.unit ? ` (${esc(field.unit)})` : '');
    const attrs = `name="${id}" data-trade-field="${esc(field.key)}"`;
    const holder = field.placeholder ? ` placeholder="${esc(field.placeholder)}"` : '';
    let input;
    if (field.type === 'select') {
      input = `<select ${attrs}><option value="">Non précisé</option>${field.options.map((o) =>
        `<option${o === value ? ' selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
    } else if (field.type === 'textarea') input = `<textarea ${attrs} rows="3" maxlength="1000"${holder}>${esc(value)}</textarea>`;
    else if (field.type === 'number') input = `<input ${attrs} type="number" min="0" step="any" inputmode="decimal" value="${esc(value)}"${holder}>`;
    else if (field.type === 'date') input = `<input ${attrs} type="date" value="${esc(value)}">`;
    else input = `<input ${attrs} maxlength="200" autocomplete="off" value="${esc(value)}"${holder}>`;
    return `<label class="field${field.type === 'textarea' ? ' field-wide' : ''}"><span>${label}</span>${input}</label>`;
  }
  const readFields = (root) => Object.fromEntries([...root.querySelectorAll('[data-trade-field]')]
    .filter((input) => input.value.trim() !== '').map((input) => [input.dataset.tradeField, input.value.trim()]));

  // ---------- Fiche service ----------

  function drawForm() {
    drawnTrade = desk.trade;
    const service = editing?.service;
    const t = trade(); // le métier d'aujourd'hui, même pour un service créé sous un autre
    const minutes = service?.duration_minutes ?? t.default_minutes;
    supplies = (service?.supplies || []).map((s) => ({ ...s }));
    const card = $('serviceCard');
    card.innerHTML = `
      <h2>${editing ? 'Modifier le service' : 'Ajouter un service'}</h2>
      <form id="serviceForm" class="product-form">
        <label class="field field-wide"><span>Nom du service</span>
          <input name="name" maxlength="150" autocomplete="off" required placeholder="${esc(t.example)}" value="${esc(editing?.name || '')}"></label>
        <label class="field field-wide"><span>Catégorie (facultatif)</span>
          <input name="category" list="categoryOptions" maxlength="100" autocomplete="off" value="${esc(editing?.category_id ? window.whatzabiCategories?.nameOf(editing.category_id) || '' : '')}"></label>
        <label class="field"><span>Prix pour le client</span>
          <input name="price" type="number" min="1" step="1" inputmode="numeric" required value="${editing?.price || ''}"></label>
        <fieldset class="desk-duration"><legend>Durée</legend>
          <label><input name="hours" type="number" min="0" max="23" step="1" inputmode="numeric" value="${Math.floor(minutes / 60)}"><span>h</span></label>
          <label><input name="minutes" type="number" min="0" max="59" step="1" inputmode="numeric" value="${minutes % 60}"><span>min</span></label></fieldset>
        <label class="desk-check field-wide"><input name="price_from" type="checkbox"${(service ? service.price_from : t.price_from) ? ' checked' : ''}>
          <span>Prix « à partir de » : le prix exact se fixe avec le client</span></label>
        <label class="field"><span>Où ?</span><select name="place">${Object.entries(t.places).map(([key, label]) =>
          `<option value="${key}"${key === (service?.place || t.default_place) ? ' selected' : ''}>${esc(label)}</option>`).join('')}</select></label>
        ${t.service_fields.map((f) => fieldHtml(f, service?.details?.[f.key])).join('')}
        <section class="desk-cost field-wide">
          <h3>Ce que ce service vous coûte</h3>
          <p class="muted small">Votre temps et ce que vous utilisez. Le client ne le voit pas.</p>
          <label class="field"><span>Valeur d’une heure de votre travail</span>
            <input name="hour_value" type="number" min="0" step="1" inputmode="numeric" value="${service?.hour_value ?? (desk.settings.hour_value || '')}"></label>
          <details><summary>Je ne sais pas combien vaut mon heure</summary>
            <div class="desk-pair"><label class="field"><span>Je veux gagner par mois</span><input data-month type="number" min="0" inputmode="numeric"></label>
            <label class="field"><span>Heures de travail par semaine</span><input data-week type="number" min="1" max="120" inputmode="numeric"></label></div></details>
          <h4>Produits et fournitures</h4>
          <div id="supplyList"></div>
          <button type="button" class="ghost" data-supply-add>Ajouter une fourniture</button>
          <dl id="serviceCost" class="desk-sum" role="status"></dl>
        </section>
        <button type="submit" class="primary-action">${editing ? 'Enregistrer le service' : 'Ajouter le service'}</button>
        ${editing ? '<button type="button" class="ghost" data-service-cancel>Annuler la modification</button>' : ''}
      </form>`;
    drawSupplies();
  }

  function drawSupplies() {
    const t = trade();
    const products = (state.products || []).filter((p) => !p.service);
    $('supplyList').innerHTML = supplies.map((s, i) => `
      <div class="desk-supply" data-supply="${i}">
        <label class="field"><span>Fourniture ${i + 1}</span><select data-supply-product>
          <option value="">Écrire moi-même</option>
          ${products.map((p) => `<option value="${p.id}"${Number(s.product_id) === Number(p.id) ? ' selected' : ''}>${esc(p.name)} (${esc(p.unit)})</option>`).join('')}</select></label>
        ${s.product_id ? '' : `<label class="field"><span>Nom</span><input data-supply-label maxlength="100" autocomplete="off" placeholder="${esc(t.supply_example)}" value="${esc(s.label || '')}"></label>
        <label class="field"><span>Prix payé</span><input data-supply-amount type="number" min="0" step="1" inputmode="numeric" value="${s.amount || ''}"></label>`}
        <label class="field"><span>${esc(t.supply_uses)}</span><input data-supply-uses type="number" min="1" step="1" inputmode="numeric" value="${s.uses || 1}"></label>
        <p class="desk-supply-cost"></p>
        <button type="button" class="ghost" data-supply-remove aria-label="Retirer la fourniture ${i + 1}">Retirer</button>
      </div>`).join('');
    drawCost();
  }

  const supplyCost = (s) => round(s.product_id ? Number(productById(s.product_id)?.purchase_price || 0) : number(s.amount), Math.max(1, number(s.uses)));
  function readForm() {
    const f = $('serviceForm').elements;
    const minutes = number(f.hours.value) * 60 + number(f.minutes.value);
    const hour = number(f.hour_value.value), price = number(f.price.value);
    const labour = round(minutes * hour, 60), used = supplies.reduce((sum, s) => sum + supplyCost(s), 0);
    return { minutes, hour, price, labour, used, cost: labour + used };
  }
  function drawCost() {
    const v = readForm();
    document.querySelectorAll('#supplyList [data-supply]').forEach((row) => {
      row.querySelector('.desk-supply-cost').textContent = `Compte pour ${fmt(supplyCost(supplies[row.dataset.supply]))} par service`;
    });
    const left = v.price - v.cost;
    $('serviceCost').innerHTML = `
      <div><dt>Votre temps (${esc(duration(v.minutes))})</dt><dd>${fmt(v.labour)}</dd></div>
      <div><dt>Fournitures</dt><dd>${fmt(v.used)}</dd></div>
      <div class="total"><dt>Coût du service</dt><dd>${fmt(v.cost)}</dd></div>
      ${v.price ? `<div class="total${left < 0 ? ' bad' : ''}"><dt>${left < 0 ? 'Vous perdez' : 'Bénéfice, votre temps déjà payé'}</dt><dd>${fmt(Math.abs(left))}</dd></div>` : ''}`;
  }

  $('serviceCard').addEventListener('input', (event) => {
    const el = event.target, row = el.closest('[data-supply]');
    if (row) {
      const s = supplies[row.dataset.supply];
      if (el.matches('[data-supply-product]')) { s.product_id = Number(el.value) || null; drawSupplies(); return; }
      if (el.matches('[data-supply-label]')) s.label = el.value;
      if (el.matches('[data-supply-amount]')) s.amount = number(el.value);
      if (el.matches('[data-supply-uses]')) s.uses = number(el.value);
    }
    if (el.matches('[data-month],[data-week]')) {
      const month = number($('serviceCard').querySelector('[data-month]').value);
      const week = number($('serviceCard').querySelector('[data-week]').value);
      // 52 semaines sur 12 mois.
      if (month && week) $('serviceForm').elements.hour_value.value = Math.round(month / (week * 52 / 12));
    }
    drawCost();
  });
  $('serviceCard').addEventListener('click', (event) => {
    if (event.target.closest('[data-supply-add]')) {
      supplies.push({ product_id: null, label: '', amount: 0, uses: 1 });
      drawSupplies();
      $('supplyList').lastElementChild.querySelector('select').focus();
    } else if (event.target.closest('[data-supply-remove]')) {
      supplies.splice(Number(event.target.closest('[data-supply]').dataset.supply), 1);
      drawSupplies();
    } else if (event.target.closest('[data-service-cancel]')) { editing = null; drawForm(); }
  });
  $('serviceCard').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = $('serviceForm'), f = form.elements, v = readForm();
    if (v.minutes < 5) { toast('Indiquez la durée du service.'); f.hours.focus(); return; }
    const button = form.querySelector('[type=submit]');
    button.disabled = true;
    try {
      const category = await window.whatzabiCategories?.ensure(f.category.value);
      const saved = await api(editing ? `/pwa/services/${editing.id}` : '/pwa/services', {
        method: editing ? 'PUT' : 'POST',
        body: JSON.stringify({
          name: f.name.value, category_id: category ?? null, price: v.price, price_from: f.price_from.checked,
          duration_minutes: v.minutes, hour_value: v.hour, place: f.place.value,
          supplies: supplies.map((s) => ({ product_id: s.product_id || null, label: s.label || '', amount: number(s.amount), uses: Math.max(1, number(s.uses)) })),
          details: readFields(form),
        }),
      });
      toast(editing ? 'Service modifié' : `« ${saved.name} » ajouté. Vous pouvez le vendre.`);
      editing = null;
      if (v.hour && !desk.settings.hour_value) desk.settings.hour_value = v.hour;
      drawForm();
      await refresh();
    } catch (error) {
      toast(error.message || 'Service non enregistré.');
      button.disabled = false;
    }
  });
  $('serviceSwitch').addEventListener('click', (event) => {
    const button = event.target.closest('[data-service-mode]');
    if (button) setMode(button.dataset.serviceMode);
  });
  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-edit-service]');
    if (button) window.whatzabiEditProduct(Number(button.dataset.editService));
    const shot = event.target.closest('[data-photo-of]');
    if (shot) window.whatzabiOnlineShop?.photo(Number(shot.dataset.photoOf));
  });
  $('settingsBusinessType').addEventListener('change', explainTrade);

  // ---------- Fenêtre commune (agenda, devis) ----------

  function dialog(title, body, { submit, danger } = {}) {
    const box = document.createElement('dialog');
    box.className = 'commercial-confirm desk-dialog';
    box.setAttribute('aria-labelledby', 'deskDialogTitle');
    box.innerHTML = `<form class="product-form"><h2 id="deskDialogTitle" class="field-wide">${esc(title)}</h2>${body}
      <p class="desk-error field-wide" role="alert"></p>
      <div class="desk-dialog-actions field-wide"><button type="submit" class="${danger ? 'danger' : 'primary'}">${esc(submit || 'Enregistrer')}</button>
      <button type="button" class="ghost" data-dialog-close>Fermer</button></div></form>`;
    document.body.append(box);
    box.addEventListener('close', () => box.remove());
    box.querySelector('[data-dialog-close]').addEventListener('click', () => box.close());
    box.showModal();
    return box;
  }
  /** Envoie le formulaire ; une erreur reste écrite dans la fenêtre, la saisie est gardée. */
  function onSubmit(box, run) {
    box.querySelector('form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const button = box.querySelector('[type=submit]'), error = box.querySelector('.desk-error');
      button.disabled = true;
      error.textContent = '';
      try { if (await run() !== false) box.close(); } catch (problem) {
        error.textContent = problem.message || 'Enregistrement impossible.';
        error.scrollIntoView({ block: 'center' });
      } finally { button.disabled = false; }
    });
  }
  /** Client déjà connu : choisir son nom remplit le téléphone. */
  function customerFields(name = '', phone = '') {
    return `<label class="field"><span>Client</span><input name="customer_name" list="deskCustomers" maxlength="100" autocomplete="off" required value="${esc(name)}"></label>
      <label class="field"><span>Téléphone (WhatsApp)</span><input name="customer_phone" type="tel" maxlength="30" autocomplete="off" value="${esc(phone)}"></label>
      <datalist id="deskCustomers">${(state.customers || []).map((c) => `<option value="${esc(c.name)}">${esc(c.phone || '')}</option>`).join('')}</datalist>`;
  }
  function wireCustomer(box) {
    const { customer_name: name, customer_phone: phone } = box.querySelector('form').elements;
    name.addEventListener('change', () => {
      const known = (state.customers || []).filter((c) => c.name === name.value);
      if (known.length === 1 && known[0].phone && !phone.value) phone.value = known[0].phone;
    });
  }
  const tail = (phone) => String(phone || '').replace(/\D/g, '').slice(-8);
  const customerId = (name, phone) => ((state.customers || []).find((c) => tail(phone).length === 8 && tail(c.phone) === tail(phone))
    || (tail(phone) ? null : (state.customers || []).find((c) => c.name.toLowerCase() === String(name).toLowerCase())))?.id || null;

  /** Une photo se voit sur la page en ligne : le bouton mène droit à cette fiche. */
  const photo = (product) => (window.whatzabiOnlineShop?.available()
    ? `<button type="button" class="ghost product-stock-action" data-photo-of="${product.id}">📷 Photo</button>` : '');
  window.whatzabiServices = {
    active, load, check, explainTrade, trade, duration, dialog, onSubmit, customerFields, wireCustomer, customerId, fieldHtml, readFields, catalogDrawn,
    desk: () => desk,
    setDesk: (data) => { desk = data; },
    mode: setMode,
    list: () => (state.products || []).filter((p) => p.service && !p.service.is_quote_line),
    summary: (product) => `${duration(product.service.duration_minutes)} · ${trade()?.places?.[product.service.place] || { shop: 'Sur place', home: 'À domicile', both: 'Sur place ou à domicile' }[product.service.place]}`,
    button: (product) => (priced() && active() ? `<div class="product-stock-actions"><button type="button" class="ghost product-stock-action" data-edit-service="${product.id}">Modifier</button>${photo(product)}</div>` : ''),
    photo: (product) => (priced() && active() ? photo(product) : ''),
    edit(product) {
      if (!active()) { toast('Choisissez votre métier dans les paramètres pour modifier ce service.'); return; }
      editing = product;
      mode = 'service';
      showTab('products');
      paint();
      drawForm();
      $('serviceCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
    },
  };

  let photos = false;
  window.addEventListener('whatzabi:online', () => {
    const on = active() && Boolean(window.whatzabiOnlineShop?.available());
    if (on !== photos) { photos = on; render(); }
  });

  const basePermissions = window.renderPermissions;
  window.renderPermissions = function () { basePermissions(); paint(); };
})();
