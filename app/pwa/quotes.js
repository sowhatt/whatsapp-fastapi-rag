// Devis des métiers de service : préparer, envoyer, suivre, planifier, vendre.
(() => {
  const S = window.whatzabiServices;
  let quotes = [];
  let filter = 'todo';
  let sequence = 0;

  const LABEL = { requested: 'Demande en ligne', draft: 'À envoyer', sent: 'Envoyé', accepted: 'Accepté', refused: 'Refusé', sold: 'Vendu' };
  const D = window.whatzabiDeliveries;
  const FILTERS = {
    todo: ['À traiter', (q) => ['requested', 'draft'].includes(q.status) || (q.status === 'accepted' && !(q.stage && D.active()))],
    sent: ['En attente du client', (q) => q.status === 'sent'],
    all: ['Tous', () => true],
  };
  const link = (q) => location.origin + q.public_path;
  const pad = (n) => String(n).padStart(2, '0');
  const isoDay = (offset) => { const d = new Date(); d.setDate(d.getDate() + offset); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const say = (text) => { $('quoteStatus').textContent = text || ''; };
  const num = (value) => Math.max(0, Math.round(Number(value) || 0));

  async function load() {
    const current = ++sequence;
    try {
      const [result] = await Promise.all([api('/pwa/quotes'), D.load()]);
      if (current !== sequence) return;
      quotes = result;
      say('');
      render();
    } catch (error) {
      if (current === sequence) say(error.isNetworkError || !navigator.onLine ? 'Pas de réseau. Les devis s’ouvrent avec une connexion.' : error.message);
    }
  }

  function details(q) {
    return S.trade(q.trade).quote_fields.filter((f) => q.details[f.key] !== undefined && q.details[f.key] !== '').map((f) =>
      `<div><dt>${esc(f.label)}</dt><dd>${esc(f.type === 'date' ? fmtDueDate(q.details[f.key]) : q.details[f.key])}${f.unit ? ' ' + esc(f.unit) : ''}</dd></div>`).join('');
  }

  /** WhatsApp avec le message prêt ; sans numéro connu, WhatsApp demande à qui l'envoyer. */
  function sendLink(q, label) {
    const text = `Bonjour ${q.customer_name}, voici votre devis n° ${q.number} de ${fmt(q.total_amount)}. Vous pouvez le lire et répondre ici : ${link(q)}`;
    return `<a class="desk-link quote-send${q.status === 'sent' ? '' : ' primary'}" data-quote-do="sent" target="_blank" rel="noopener" href="https://wa.me/${q.whatsapp || ''}?text=${encodeURIComponent(text)}">${label}</a>`;
  }

  /** Devis enregistré : l'envoi est proposé tout de suite. */
  function offerToSend(q) {
    const box = S.dialog(`Devis n° ${q.number} enregistré`, `
      <p class="field-wide">${esc(q.customer_name)} · Total ${fmt(q.total_amount)}</p>
      <div class="field-wide">${sendLink(q, 'Envoyer le devis')}</div>
      <p class="muted field-wide">WhatsApp s’ouvre avec le message prêt${q.whatsapp ? '' : ' ; choisissez-y le contact'}. Le client lit le devis et peut l’accepter.</p>`);
    box.querySelector('[type=submit]').remove();
    box.querySelector('[data-dialog-close]').textContent = 'Envoyer plus tard';
    box.querySelector('.quote-send').addEventListener('click', () => { box.close(); void markSent(q); });
  }
  async function markSent(q) {
    try {
      await decide(q.id, 'sent');
      toast('Devis marqué « Envoyé »');
    } catch (error) { toast(error.message || 'Action impossible.'); }
  }

  function card(q) {
    const label = q.expired ? 'Expiré' : LABEL[q.status];
    const ready = ['draft', 'sent'].includes(q.status) && q.items.length;
    const open = ['requested', 'draft', 'sent'].includes(q.status);
    return `<article class="card quote-card" data-quote="${q.id}">
      <div class="quote-head"><div><h3>${esc(q.customer_name)}</h3><p class="muted">Devis n° ${q.number}${q.trade && q.trade !== S.desk()?.trade ? ` (${esc(S.trade(q.trade).label.toLowerCase())})` : ''} · ${esc(fmtDueDate(q.created_at.slice(0, 10)))}</p></div>
        <span class="badge quote-${q.expired ? 'refused' : q.status}">${label}</span></div>
      ${q.items.length ? `<ul class="quote-lines">${q.items.map((l) => `<li><span>${esc(l.label)}${l.quantity > 1 ? ` × ${l.quantity}` : ''}</span><span>${fmt(l.quantity * l.unit_price)}</span></li>`).join('')}</ul>
      <p class="quote-total"><span>Total</span><strong>${fmt(q.total_amount)}</strong></p>` : ''}
      ${details(q) ? `<dl class="quote-details">${details(q)}</dl>` : ''}
      ${q.notes ? `<p class="muted desk-notes">${esc(q.notes)}</p>` : ''}
      <div class="desk-actions">
        ${q.status === 'requested' ? '<button type="button" data-quote-do="edit">Fixer le prix et envoyer</button>' : ''}
        ${ready ? sendLink(q, q.status === 'sent' ? 'Renvoyer le devis' : 'Envoyer le devis')
          + '<button type="button" class="ghost" data-quote-do="copy">Copier le lien</button>' : ''}
        ${q.status === 'accepted' ? '<button type="button" data-quote-do="sell">Faire la vente</button><button type="button" class="ghost" data-quote-do="plan">Fixer un rendez-vous</button>' : ''}
        ${open && q.status !== 'requested' ? '<button type="button" class="ghost" data-quote-do="edit">Modifier</button><button type="button" class="ghost" data-quote-do="accepted">Le client accepte</button>' : ''}
        ${open || q.status === 'accepted' ? '<button type="button" class="ghost" data-quote-do="refused">Refusé</button>' : ''}
      </div></article>`;
  }

  function render() {
    const jobs = D.active();
    if (filter === 'deliver' && !jobs) filter = 'todo';
    const chip = (key, label, n) => `<button type="button" data-quote-filter="${key}" aria-pressed="${key === filter}">${label} <b>${n}</b></button>`;
    $('quoteOrder').hidden = !jobs;
    $('quoteFilters').innerHTML = (jobs ? chip('deliver', 'À livrer', D.count()) : '')
      + Object.entries(FILTERS).map(([key, [label, test]]) => chip(key, label, quotes.filter(test).length)).join('');
    if (filter === 'deliver') { $('quoteList').innerHTML = D.html(); return; }
    const shown = quotes.filter(FILTERS[filter][1]);
    $('quoteList').innerHTML = shown.length ? shown.map(card).join('')
      : `<p class="card muted">${quotes.length ? 'Aucun devis ici.' : 'Aucun devis. Préparez-en un avant un travail dont le prix dépend du client.'}</p>`;
  }

  // ---------- Écrire un devis ----------

  /** `order` : le client est d'accord tout de suite, sa commande entre dans le suivi sans attendre une réponse. */
  function openForm(quote = null, { order = false } = {}) {
    const t = S.trade(quote?.trade);
    let lines = (quote?.items || []).map((l) => ({ ...l }));
    if (!lines.length) lines = [{ product_id: null, label: '', quantity: 1, unit_price: 0, unit_cost: 0 }];
    const services = S.list(), products = (state.products || []).filter((p) => !p.service);
    const M = window.whatzabiMeasures, measures = t.quote_fields.filter(M.isMeasure);
    const box = S.dialog(quote ? `Devis n° ${quote.number}` : order ? 'Nouvelle commande' : 'Nouveau devis', `
      ${S.customerFields(quote?.customer_name, quote?.customer_phone || '')}
      ${t.quote_fields.map((f) => (f === measures[0] ? M.html : '') + S.fieldHtml(f, quote?.details?.[f.key])).join('')}
      <section class="field-wide desk-cost"><h3>Prix</h3><div data-lines></div>
        <button type="button" class="ghost" data-line-add>Ajouter une ligne</button><dl class="desk-sum" data-sum role="status"></dl></section>
      <label class="field"><span>Acompte${order ? '' : ' demandé'}</span><input name="deposit" type="number" min="0" step="1" inputmode="numeric" value="${quote?.deposit_amount || ''}"></label>
      <label class="field"${order ? ' hidden' : ''}><span>Valable jusqu’au</span><input name="valid_until" type="date" min="${isoDay(0)}" value="${quote?.valid_until || isoDay(15)}"></label>
      <label class="field field-wide"><span>Précisions pour le client</span><textarea name="notes" rows="3" maxlength="1000" placeholder="Ex. ce qui est compris, le délai">${esc(quote?.notes || '')}</textarea></label>`,
    { submit: order ? 'Enregistrer la commande' : 'Enregistrer le devis' });
    const f = box.querySelector('form').elements, holder = box.querySelector('[data-lines]');
    S.wireCustomer(box);
    M.wire(box, measures);
    const due = box.querySelector('[data-trade-field=delivery_date]');
    if (order && due) { due.required = true; due.min = isoDay(0); }
    const option = (p) => (l) => `<option value="${p.id}"${Number(l.product_id) === Number(p.id) ? ' selected' : ''}>${esc(p.name)}</option>`;
    const draw = () => {
      holder.innerHTML = lines.map((l, i) => `<div class="desk-supply" data-line="${i}">
        <label class="field field-wide"><span>Ligne ${i + 1}</span><select data-k="product_id"><option value="">Écrire moi-même</option>
          ${services.length ? `<optgroup label="Mes services">${services.map((p) => option(p)(l)).join('')}</optgroup>` : ''}
          ${products.length ? `<optgroup label="Mes produits">${products.map((p) => option(p)(l)).join('')}</optgroup>` : ''}</select></label>
        ${l.product_id ? '' : `<label class="field field-wide"><span>Travail ou fourniture</span><input data-k="label" maxlength="150" autocomplete="off" required value="${esc(l.label)}" placeholder="${esc(t.example)}"></label>`}
        <label class="field"><span>Quantité</span><input data-k="quantity" type="number" min="1" step="1" inputmode="numeric" required value="${l.quantity}"></label>
        <label class="field"><span>Prix pour le client</span><input data-k="unit_price" type="number" min="1" step="1" inputmode="numeric" required value="${l.unit_price || ''}"></label>
        ${l.product_id ? '' : `<label class="field field-wide"><span>Ce que ça vous coûte (le client ne le voit pas)</span><input data-k="unit_cost" type="number" min="0" step="1" inputmode="numeric" value="${l.unit_cost || ''}"></label>`}
        ${lines.length > 1 ? `<button type="button" class="ghost" data-line-remove aria-label="Retirer la ligne ${i + 1}">Retirer</button>` : ''}</div>`).join('');
      sum();
    };
    const costOf = (l) => (l.product_id ? Number(productById(l.product_id)?.purchase_price || 0) : num(l.unit_cost));
    const sum = () => {
      const total = lines.reduce((s, l) => s + num(l.quantity) * num(l.unit_price), 0);
      const cost = lines.reduce((s, l) => s + num(l.quantity) * costOf(l), 0);
      box.querySelector('[data-sum]').innerHTML = `<div class="total"><dt>Total pour le client</dt><dd>${fmt(total)}</dd></div>
        <div><dt>Votre coût</dt><dd>${fmt(cost)}</dd></div>
        <div class="${total < cost ? 'bad' : ''}"><dt>${total < cost ? 'Vous perdez' : 'Votre bénéfice'}</dt><dd>${fmt(Math.abs(total - cost))}</dd></div>`;
    };
    holder.addEventListener('input', (event) => {
      const row = event.target.closest('[data-line]'), key = event.target.dataset.k, l = lines[row.dataset.line];
      if (key === 'product_id') {
        const p = productById(event.target.value);
        Object.assign(l, p ? { product_id: p.id, label: p.name, unit_price: Number(p.price) } : { product_id: null, label: '' });
        draw();
      } else { l[key] = key === 'label' ? event.target.value : num(event.target.value); sum(); }
    });
    box.addEventListener('click', (event) => {
      if (event.target.closest('[data-line-add]')) {
        lines.push({ product_id: null, label: '', quantity: 1, unit_price: 0, unit_cost: 0 });
        draw();
        holder.lastElementChild.querySelector('select').focus();
      } else if (event.target.closest('[data-line-remove]')) { lines.splice(Number(event.target.closest('[data-line]').dataset.line), 1); draw(); }
    });
    draw();
    S.onSubmit(box, async () => {
      const saved = await api(quote ? `/pwa/quotes/${quote.id}` : '/pwa/quotes', { method: quote ? 'PUT' : 'POST', body: JSON.stringify({
        customer_name: f.customer_name.value, customer_phone: f.customer_phone.value || null, details: S.readFields(box),
        items: lines.map((l) => ({ product_id: l.product_id || null, label: l.label, quantity: num(l.quantity), unit_price: num(l.unit_price), unit_cost: num(l.unit_cost) })),
        deposit_amount: num(f.deposit.value), valid_until: order ? null : f.valid_until.value || null, notes: f.notes.value }) });
      if (measures.some((m) => saved.details[m.key])) void refresh(); // la fiche du client a pu être créée
      if (order) return saveOrder(saved);
      filter = 'todo';
      await load();
      offerToSend(saved);
    });
  }

  async function saveOrder(saved) {
    const accepted = await api(`/pwa/quotes/${saved.id}/status`, { method: 'POST', body: JSON.stringify({ status: 'accepted' }) });
    filter = 'deliver';
    await load();
    await D.changed();
    if (accepted.deposit_amount) void sell(accepted.id, async () => { await D.changed(); D.tell(accepted.id); }, true);
    else D.offerToTell({ ...accepted, remaining_amount: accepted.total_amount });
  }

  // ---------- Vendre ----------

  async function sell(id, after, deposit = !after) {
    let q = quotes.find((x) => x.id === id);
    if (!q) { await load(); q = quotes.find((x) => x.id === id); }
    if (!q) return toast('Devis introuvable.');
    if (q.status === 'sold') { await after?.(); return toast('Ce devis est déjà vendu.'); }
    const box = S.dialog(`Vente du devis n° ${q.number}`, `
      <p class="field-wide">${esc(q.customer_name)} · Total ${fmt(q.total_amount)}</p>
      <label class="field"><span>Reçu maintenant</span><input name="paid" type="number" min="0" max="${q.total_amount}" step="1" inputmode="numeric" required value="${q.deposit_amount && deposit ? q.deposit_amount : q.total_amount}"></label>
      <label class="field"><span>Moyen de paiement</span><select name="channel">${$('expressDepositChannel').innerHTML}</select></label>
      <label class="field field-wide" data-due><span>Le reste est à payer avant le</span><input name="due" type="date" min="${isoDay(0)}" value="${q.due_date && q.due_date > isoDay(0) ? q.due_date : isoDay(30)}"></label>`, { submit: 'Enregistrer la vente' });
    const f = box.querySelector('form').elements;
    const sync = () => { const rest = num(f.paid.value) < q.total_amount; box.querySelector('[data-due]').hidden = !rest; f.due.required = rest; };
    f.paid.addEventListener('input', sync);
    sync();
    S.onSubmit(box, async () => {
      const out = await api(`/pwa/quotes/${id}/sale`, { method: 'POST', body: JSON.stringify({
        paid_amount: num(f.paid.value), payment_channel: f.channel.value, due_date: num(f.paid.value) < q.total_amount ? f.due.value : null }) });
      toast(`Vente #${out.sale_number ?? out.sale_id} enregistrée`);
      await after?.();
      await load();
      await refresh();
    });
  }

  async function decide(id, status) {
    await api(`/pwa/quotes/${id}/status`, { method: 'POST', body: JSON.stringify({ status }) });
    await load();
  }

  $('quotes').addEventListener('click', async (event) => {
    if (event.target.closest('[data-delivery]')) return D.act(event);
    const chosen = event.target.closest('[data-quote-filter]');
    if (chosen) { filter = chosen.dataset.quoteFilter; render(); return; }
    const button = event.target.closest('[data-quote-do]');
    if (!button) return;
    const q = quotes.find((x) => x.id === Number(button.closest('[data-quote]').dataset.quote));
    if (!q) return;
    const action = button.dataset.quoteDo;
    if (action === 'edit') return openForm(q);
    if (action === 'sell') return void sell(q.id);
    if (action === 'plan') return window.whatzabiAgenda.openForm({ customer_name: q.customer_name, customer_phone: q.customer_phone, quote_id: q.id,
      product_id: q.items.find((l) => S.list().some((p) => p.id === l.product_id))?.product_id || null,
      address: q.details.address || '', kind: S.trade().appointments.at(-1) });
    try {
      if (action === 'copy') {
        // Le lien ne s'ouvre qu'une fois le devis envoyé.
        if (q.status === 'draft') await decide(q.id, 'sent');
        try { await navigator.clipboard.writeText(link(q)); toast('Lien copié : envoyez-le au client.'); } catch { window.prompt('Lien du devis', link(q)); }
        return;
      }
      if (action === 'refused') {
        const box = S.dialog(`Classer le devis n° ${q.number} comme refusé ?`, '<p class="field-wide">Le client ne pourra plus l’accepter.</p>', { submit: 'Classer comme refusé', danger: true });
        return S.onSubmit(box, () => decide(q.id, 'refused'));
      }
      if (action === 'sent') return await markSent(q);
      await decide(q.id, action);
      if (action === 'accepted') toast(D.active() ? 'Devis accepté. La commande est dans « À livrer ».' : 'Devis accepté. Fixez le rendez-vous ou faites la vente.');
    } catch (error) { toast(error.message || 'Action impossible.'); }
  });
  $('quoteAdd').addEventListener('click', () => openForm());
  $('quoteOrder').addEventListener('click', () => openForm(null, { order: true }));
  window.addEventListener('whatzabi:trade', render);
  window.addEventListener('whatzabi:deliveries', () => { if ($('quotes').classList.contains('active')) render(); });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'quotes') void S.load().then(load);
  };
  window.whatzabiQuotes = { sell, openForm, show: (name) => { filter = name; showTab('quotes'); } };
})();
