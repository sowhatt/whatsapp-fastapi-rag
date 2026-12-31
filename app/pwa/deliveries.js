// Métiers à délai (couture) : ce qu'il faut livrer, où en est chaque commande, et le message au client.
(() => {
  const S = window.whatzabiServices;
  let data = { today: '', items: [] };
  let sequence = 0;

  const parse = (key) => { const [y, m, d] = key.split('-').map(Number); return new Date(y, m - 1, d); };
  const write = (key) => new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(parse(key));
  const days = (q) => (q.due_date ? Math.round((parse(q.due_date) - parse(data.today)) / 86400000) : null);
  const stages = (q) => S.trade(q.trade).stages || [];
  const at = (q) => stages(q).findIndex((s) => s.key === q.stage);
  const job = () => S.trade()?.job;
  const active = () => S.active() && Boolean(job()) && can('sale.price_override');
  const garment = (q) => q.details.garment || q.items[0]?.label || `Devis n° ${q.number}`;

  const GROUPS = [
    ['late', 'En retard', (q) => q.stage !== 'ready' && days(q) !== null && days(q) < 0],
    ['today', 'À livrer aujourd’hui', (q) => q.stage !== 'ready' && days(q) === 0],
    ['ready', 'Prêtes, à remettre au client', (q) => q.stage === 'ready'],
    ['week', 'Dans les 7 jours', (q) => q.stage !== 'ready' && days(q) > 0 && days(q) <= 7],
    ['later', 'Plus tard', (q) => q.stage !== 'ready' && days(q) > 7],
    ['open', 'Sans date', (q) => q.stage !== 'ready' && days(q) === null],
  ];

  async function load() {
    if (!active()) { data = { today: '', items: [] }; return data; }
    const current = ++sequence;
    const result = await api('/pwa/quotes/deliveries');
    if (current === sequence) data = result;
    return data;
  }

  function delay(q) {
    const n = days(q);
    if (n === null) return 'Pas de date';
    if (n < 0) return `${q.stage === 'ready' ? 'Prévue' : 'En retard'} depuis ${n === -1 ? 'hier' : `${-n} jours`}`;
    return n === 0 ? 'Aujourd’hui' : n === 1 ? 'Demain' : `Dans ${n} jours`;
  }

  /** WhatsApp avec le message prêt : l'étape, la date et la page de suivi. */
  function tellLink(q, label, primary) {
    const stage = stages(q)[at(q)];
    const date = q.due_date && days(q) >= 0 && !['ready', 'delivered'].includes(q.stage) ? ` Livraison prévue le ${write(q.due_date)}.` : '';
    const text = `Bonjour ${q.customer_name}, ${stage.client.charAt(0).toLowerCase()}${stage.client.slice(1)}${date} Suivez votre commande ici : ${location.origin}${q.public_path}${['fitting', 'ready'].includes(q.stage) ? window.whatzabiWayText?.() || '' : ''}`;
    return `<a class="desk-link${primary ? ' primary quote-send' : ''}" data-tell target="_blank" rel="noopener" href="https://wa.me/${q.whatsapp || ''}?text=${encodeURIComponent(text)}">${label}</a>`;
  }

  function card(q) {
    const next = stages(q)[at(q) + 1], late = days(q) !== null && days(q) < 0 && q.stage !== 'ready';
    return `<article class="card delivery-card${late ? ' late' : ''}" data-delivery="${q.id}">
      <div class="quote-head"><div><h3>${esc(garment(q))}</h3><p>${esc(q.customer_name)}</p></div>
        <span class="badge delivery-${q.stage}">${esc(stages(q)[at(q)].label)}</span></div>
      <p class="delivery-when">${q.due_date ? `<strong>${esc(write(q.due_date))}</strong> · ` : ''}<span>${delay(q)}</span></p>
      ${q.remaining_amount ? `<p class="muted">Reste à payer : ${fmt(q.remaining_amount)}</p>` : '<p class="muted">Tout est payé</p>'}
      <div class="desk-actions">
        ${next ? `<button type="button" data-delivery-do="next">${next.key === 'delivered' ? 'Remise au client' : `Passer à « ${esc(next.label)} »`}</button>` : ''}
        ${tellLink(q, 'Prévenir le client')}
        <button type="button" class="ghost" data-delivery-do="edit">Étape et date</button>
        ${q.status === 'accepted' ? '<button type="button" class="ghost" data-delivery-do="sell">Encaisser</button>' : ''}
      </div></article>`;
  }

  const summary = () => GROUPS.slice(0, 4).map(([key, , test]) => [key, data.items.filter(test).length]).filter(([, n]) => n)
    .map(([key, n]) => ({ late: `${n} en retard`, today: `${n} aujourd’hui`, ready: n > 1 ? `${n} prêtes` : '1 prête', week: `${n} dans les 7 jours` })[key]).join(' · ');

  const HOME_CARDS = 3;
  /** `short` : l'accueil montre les premières qui pressent, « Tout voir » mène au reste. */
  function html(short = false) {
    let room = short ? HOME_CARDS : Infinity;
    const shown = GROUPS.filter(([key]) => !short || !['later', 'open'].includes(key)).map(([key, title, test]) => {
      const all = data.items.filter(test), list = all.slice(0, room);
      room -= list.length;
      return [key, title, list, all.length];
    }).filter(([, , list]) => list.length);
    if (shown.length) return shown.map(([key, title, list, total]) => `<h3 class="delivery-group ${key}">${title} <b>${total}</b></h3>${list.map(card).join('')}`).join('');
    const { one, many } = job() || { one: 'commande', many: 'commandes' };
    return `<p class="card muted">${data.items.length ? `Rien à livrer dans les 7 jours. ${data.items.length > 1 ? `${data.items.length} ${many} attendent` : `1 ${one} attend`} plus tard.` : `Aucune ${one} à livrer. Enregistrez une commande avec sa date de livraison.`}</p>`;
  }

  async function changed() {
    await load().catch(() => {});
    window.dispatchEvent(new Event('whatzabi:deliveries'));
  }

  /** L'étape est enregistrée : on propose tout de suite de prévenir le client. */
  function offerToTell(q) {
    const label = stages(q)[at(q)].label, owed = q.stage === 'delivered' && q.remaining_amount;
    const box = S.dialog(`${garment(q)} : ${label.toLowerCase()}`, `
      <p class="field-wide">${esc(q.customer_name)}${owed ? ` · <strong>Reste à payer : ${fmt(q.remaining_amount)}</strong>` : ''}</p>
      ${owed ? `<div class="field-wide"><button type="button" data-collect class="ghost">${q.status === 'accepted' ? 'Encaisser' : 'Voir ce que le client doit'}</button></div>` : ''}
      <div class="field-wide">${tellLink(q, 'Prévenir le client', true)}</div>
      <p class="muted field-wide">${q.client_follows ? 'Ce client a activé l’alerte : son téléphone vient aussi d’être prévenu.' : `WhatsApp s’ouvre avec le message prêt${q.whatsapp ? '' : ' ; choisissez-y le contact'}.`}</p>`);
    box.querySelector('[type=submit]').remove();
    box.querySelector('[data-dialog-close]').textContent = 'Fermer';
    box.querySelector('[data-tell]').addEventListener('click', () => box.close());
    box.querySelector('[data-collect]')?.addEventListener('click', () => {
      box.close();
      if (q.status === 'accepted') void window.whatzabiQuotes.sell(q.id, changed); else showTab('customers');
    });
  }

  async function save(q, body) {
    const saved = await api(`/pwa/quotes/${q.id}/progress`, { method: 'POST', body: JSON.stringify(body) });
    await changed();
    return saved;
  }

  function edit(q) {
    const box = S.dialog(garment(q), `
      <label class="field"><span>Étape</span><select name="stage">${stages(q).map((s) => `<option value="${s.key}"${s.key === q.stage ? ' selected' : ''}>${esc(s.label)}</option>`).join('')}</select></label>
      <label class="field"><span>À livrer le</span><input name="due_date" type="date" value="${q.due_date || ''}"></label>`, { submit: 'Enregistrer' });
    const f = box.querySelector('form').elements;
    S.onSubmit(box, async () => { offerToTell(await save(q, { stage: f.stage.value, due_date: f.due_date.value || null })); });
  }

  async function act(event) {
    const button = event.target.closest('[data-delivery-do]');
    if (!button) return;
    const q = data.items.find((x) => x.id === Number(button.closest('[data-delivery]').dataset.delivery));
    if (!q) return;
    const action = button.dataset.deliveryDo;
    if (action === 'edit') return edit(q);
    if (action === 'sell') return void window.whatzabiQuotes.sell(q.id, changed);
    button.disabled = true;
    try { offerToTell(await save(q, { stage: stages(q)[at(q) + 1].key })); }
    catch (error) { toast(error.message || 'Action impossible.'); button.disabled = false; }
  }

  window.whatzabiDeliveries = { active, load, html, summary, act, changed, offerToTell, tell: (id) => { const q = data.items.find((x) => x.id === id); if (q) offerToTell(q); }, count: () => data.items.length,
    title: () => { const many = job()?.many || 'commandes'; return `${many.charAt(0).toUpperCase()}${many.slice(1)} à livrer`; } };
})();
