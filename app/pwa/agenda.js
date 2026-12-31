// Agenda des métiers de service : la semaine, le jour, les demandes venues de la boutique en ligne.
(() => {
  const S = window.whatzabiServices;
  let day = '';
  let data = { items: [], requests: [], now: '' };
  let sequence = 0;

  const pad = (n) => String(n).padStart(2, '0');
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const parse = (key) => { const [y, m, d] = key.split('-').map(Number); return new Date(y, m - 1, d); };
  const shift = (key, days) => { const d = parse(key); d.setDate(d.getDate() + days); return iso(d); };
  const monday = (key) => shift(key, -((parse(key).getDay() + 6) % 7));
  const today = () => (data.now || S.desk()?.now || iso(new Date())).slice(0, 10);
  const write = (key, options) => new Intl.DateTimeFormat('fr-FR', options).format(parse(key));
  const upper = (text) => text.charAt(0).toUpperCase() + text.slice(1);
  const hour = (value) => value.slice(11, 16).replace(':', ' h ').replace(' h 00', ' h');
  const say = (text) => { $('agendaStatus').textContent = text || ''; };
  const LABEL = { requested: 'À confirmer', confirmed: 'Confirmé', done: 'Terminé', cancelled: 'Annulé', missed: 'Client absent' };

  function endOf(item) {
    const d = new Date(item.starts_at + ':00');
    d.setMinutes(d.getMinutes() + item.duration_minutes);
    return `${iso(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  async function load(target) {
    if (target) day = target;
    if (!day) day = today();
    const from = monday(day), current = ++sequence;
    render();
    try {
      const result = await api(`/pwa/agenda?since=${from}&until=${shift(from, 6)}`);
      if (current !== sequence) return;
      data = result;
      say('');
      render();
    } catch (error) {
      if (current === sequence) say(error.isNetworkError || !navigator.onLine ? 'Pas de réseau. L’agenda s’ouvre avec une connexion.' : error.message);
    }
  }

  function message(item) {
    const when = `${write(item.starts_at.slice(0, 10), { weekday: 'long', day: 'numeric', month: 'long' })} à ${hour(item.starts_at)}`;
    const what = item.service_name || item.kind;
    const shop = state.merchant?.shop_name ? ` ${state.merchant.shop_name}` : '';
    return item.status === 'requested' || item.status === 'confirmed'
      ? `Bonjour ${item.customer_name}, votre rendez-vous est confirmé : ${what}, ${when}.${item.place === 'shop' ? window.whatzabiWayText?.() || '' : ''} À bientôt !${shop ? '\n' + shop.trim() : ''}`
      : `Bonjour ${item.customer_name},`;
  }

  function card(item, withDay = false) {
    const place = item.place === 'home' ? `Chez le client${item.address ? ' : ' + item.address : ''}` : '';
    const open = item.status === 'requested' || item.status === 'confirmed';
    const wa = item.whatsapp ? `<a class="desk-link" target="_blank" rel="noopener" href="https://wa.me/${item.whatsapp}?text=${encodeURIComponent(message(item))}">Écrire sur WhatsApp</a>` : '';
    return `<article class="card agenda-item ${item.status}">
      <div class="agenda-time"><strong>${hour(item.starts_at)}</strong><span>${hour(endOf(item))}</span></div>
      <div class="agenda-body">
        ${withDay ? `<p class="agenda-date">${esc(upper(write(item.starts_at.slice(0, 10), { weekday: 'long', day: 'numeric', month: 'long' })))}</p>` : ''}
        <h4>${esc(item.customer_name)}</h4>
        <p>${esc(item.service_name || item.kind)}${item.service_name && item.kind !== 'Rendez-vous' ? ` · ${esc(item.kind)}` : ''}</p>
        ${place ? `<p class="muted">${esc(place)}</p>` : ''}
        ${item.notes ? `<p class="muted desk-notes">${esc(item.notes)}</p>` : ''}
        ${item.status === 'confirmed' ? '' : `<span class="badge">${LABEL[item.status]}</span>`}${item.source === 'online' ? ' <span class="badge">Boutique en ligne</span>' : ''}
        <div class="desk-actions" data-appointment="${item.id}">
          ${item.status === 'requested' ? '<button type="button" data-do="confirmed">Confirmer</button>' : ''}
          ${item.status === 'confirmed' ? `<button type="button" data-do="finish">${item.product_id || item.quote_id ? 'Encaisser' : 'Terminé'}</button>` : ''}
          ${open ? wa : ''}
          ${open ? '<button type="button" class="ghost" data-do="edit">Modifier</button><button type="button" class="ghost" data-do="cancel">Annuler</button>' : ''}
        </div>
      </div></article>`;
  }

  function render() {
    const from = monday(day), last = shift(from, 6);
    $('agendaMonth').textContent = `${write(from, { day: 'numeric', month: 'short' })} – ${write(last, { day: 'numeric', month: 'short', year: 'numeric' })}`;
    const openDays = S.desk()?.settings.open_days || [];
    $('agendaDays').innerHTML = [...Array(7).keys()].map((i) => {
      const key = shift(from, i);
      const count = data.items.filter((a) => a.starts_at.startsWith(key) && !['cancelled', 'missed'].includes(a.status)).length;
      return `<button type="button" data-agenda-day="${key}" class="${key === day ? 'on' : ''}${key === today() ? ' now' : ''}${openDays.includes(i + 1) ? '' : ' closed'}"
        aria-pressed="${key === day}" aria-label="${esc(write(key, { weekday: 'long', day: 'numeric', month: 'long' }))}, ${count} rendez-vous">
        <small>${esc(write(key, { weekday: 'short' }).slice(0, 3))}</small><b>${parse(key).getDate()}</b><i>${count || ''}</i></button>`;
    }).join('');
    $('agendaDayTitle').textContent = upper(write(day, { weekday: 'long', day: 'numeric', month: 'long' }));
    $('agendaToday').hidden = day === today();
    const items = data.items.filter((a) => a.starts_at.startsWith(day));
    $('agendaList').innerHTML = items.length ? items.map((a) => card(a)).join('')
      : `<p class="card muted">Aucun rendez-vous ce jour${openDays.includes(((parse(day).getDay() + 6) % 7) + 1) ? '' : ' (vous êtes fermé)'}.</p>`;
    $('agendaRequests').hidden = !data.requests.length;
    $('agendaRequestList').innerHTML = data.requests.map((a) => card(a, true)).join('');
  }

  async function info() {
    if (!S.active() || $('moreAgenda').hidden) return;
    const now = (S.desk()?.now || '').slice(0, 10);
    if (!now) return;
    try {
      const key = iso(new Date());
      const seen = await api(`/pwa/agenda?since=${key}&until=${key}`);
      const count = seen.items.filter((a) => a.status === 'confirmed').length;
      $('moreAgendaInfo').textContent = seen.requests.length
        ? `${seen.requests.length} demande${seen.requests.length > 1 ? 's' : ''} à confirmer`
        : count ? `${count} rendez-vous aujourd’hui` : 'Aucun rendez-vous aujourd’hui';
    } catch { /* le menu garde son texte */ }
  }

  // ---------- Ajouter ou modifier ----------

  function openForm(item = {}, { after, fresh } = {}) {
    const t = S.trade();
    const services = S.list();
    const at = item.starts_at || `${(!fresh && day) || today()}T`;
    const minutes = item.duration_minutes || services.find((p) => p.id === item.product_id)?.service.duration_minutes || t.default_minutes;
    const box = S.dialog(item.id ? 'Modifier le rendez-vous' : 'Nouveau rendez-vous', `
      ${S.customerFields(item.customer_name, item.customer_phone || '')}
      ${t.appointments.length > 1 || item.kind && !t.appointments.includes(item.kind) ? `<label class="field"><span>Pour</span><select name="kind">${
        [...new Set([...t.appointments, ...(item.kind ? [item.kind] : [])])].map((k) => `<option${k === item.kind ? ' selected' : ''}>${esc(k)}</option>`).join('')}</select></label>` : ''}
      <label class="field"><span>Service</span><select name="product_id"><option value="">Non précisé</option>${
        services.map((p) => `<option value="${p.id}"${p.id === item.product_id ? ' selected' : ''}>${esc(p.name)} (${S.duration(p.service.duration_minutes)})</option>`).join('')}</select></label>
      <label class="field"><span>Jour</span><input name="date" type="date" required value="${at.slice(0, 10)}"></label>
      <label class="field"><span>Heure</span><input name="time" type="time" required value="${at.slice(11, 16)}"></label>
      <label class="field"><span>Durée (minutes)</span><input name="duration" type="number" min="5" max="1440" step="1" inputmode="numeric" required value="${minutes}"></label>
      <label class="field"><span>Où ?</span><select name="place"><option value="shop">${esc(t.places.shop)}</option><option value="home"${
        (item.place || (t.default_place === 'home' ? 'home' : 'shop')) === 'home' ? ' selected' : ''}>${esc(t.places.home)}</option></select></label>
      <label class="field field-wide" data-address><span>Adresse</span><input name="address" maxlength="255" autocomplete="off" placeholder="Quartier, repère" value="${esc(item.address || '')}"></label>
      <label class="field field-wide"><span>Note</span><textarea name="notes" rows="2" maxlength="500">${esc(item.notes || '')}</textarea></label>`);
    const f = box.querySelector('form').elements;
    S.wireCustomer(box);
    const place = () => { box.querySelector('[data-address]').hidden = f.place.value !== 'home'; };
    f.place.addEventListener('change', place);
    place();
    f.product_id.addEventListener('change', () => {
      const chosen = services.find((p) => String(p.id) === f.product_id.value);
      if (chosen) f.duration.value = chosen.service.duration_minutes;
    });
    S.onSubmit(box, async () => {
      const body = {
        kind: f.kind?.value || item.kind || t.appointments[0], product_id: Number(f.product_id.value) || null, quote_id: item.quote_id || null,
        customer_name: f.customer_name.value, customer_phone: f.customer_phone.value || null,
        starts_at: `${f.date.value}T${f.time.value.slice(0, 5)}`, duration_minutes: Number(f.duration.value),
        place: f.place.value, address: f.place.value === 'home' ? f.address.value : null, notes: f.notes.value,
      };
      const send = (force) => api(item.id ? `/pwa/agenda/${item.id}` : '/pwa/agenda', { method: item.id ? 'PUT' : 'POST', body: JSON.stringify({ ...body, force }) });
      try { await send(Boolean(box.dataset.force)); } catch (error) {
        if (error.status !== 409) throw error;
        // Deuxième appui : la personne a vu le chevauchement et garde ce rendez-vous.
        box.dataset.force = '1';
        box.querySelector('[type=submit]').textContent = 'Garder quand même';
        throw new Error('Il y a déjà un rendez-vous à cette heure. Changez l’heure, ou gardez les deux.');
      }
      toast('Rendez-vous enregistré');
      after?.();
      showTab('agenda');
      await load(f.date.value);
    });
    ['date', 'time', 'duration'].forEach((name) => f[name].addEventListener('input', () => {
      delete box.dataset.force;
      box.querySelector('[type=submit]').textContent = 'Enregistrer';
    }));
  }

  function openHours() {
    const s = S.desk().settings;
    const names = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'];
    const box = S.dialog('Mes horaires', `
      <fieldset class="desk-days field-wide"><legend>Jours de travail</legend>${names.map((n, i) =>
        `<label class="desk-check"><input type="checkbox" name="day" value="${i + 1}"${s.open_days.includes(i + 1) ? ' checked' : ''}><span>${n}</span></label>`).join('')}</fieldset>
      <label class="field"><span>Début</span><input name="opens_at" type="time" required value="${s.opens_at}"></label>
      <label class="field"><span>Fin</span><input name="closes_at" type="time" required value="${s.closes_at}"></label>
      <label class="field field-wide"><span>Clients pris en même temps</span><input name="capacity" type="number" min="1" max="50" inputmode="numeric" required value="${s.capacity}">
        <small class="muted">1 si vous travaillez en solo. 3 si trois personnes travaillent en même temps.</small></label>
      <label class="desk-check field-wide"><input name="online_booking" type="checkbox"${s.online_booking ? ' checked' : ''}><span>Mes clients peuvent demander un rendez-vous dans ma boutique en ligne</span></label>`);
    const f = box.querySelector('form').elements;
    S.onSubmit(box, async () => {
      S.setDesk(await api('/pwa/service-desk/settings', { method: 'PUT', body: JSON.stringify({
        hour_value: s.hour_value, open_days: [...box.querySelectorAll('[name=day]:checked')].map((i) => Number(i.value)),
        opens_at: f.opens_at.value.slice(0, 5), closes_at: f.closes_at.value.slice(0, 5), capacity: Number(f.capacity.value), online_booking: f.online_booking.checked }) }));
      toast('Horaires enregistrés');
      render();
    });
  }

  function confirmCancel(item) {
    const box = S.dialog('Annuler ce rendez-vous ?', `<p class="field-wide">${esc(item.customer_name)}, ${esc(write(item.starts_at.slice(0, 10), { weekday: 'long', day: 'numeric', month: 'long' }))} à ${hour(item.starts_at)}. Le client n’est pas prévenu automatiquement.</p>
      <label class="desk-check field-wide"><input type="checkbox" name="missed"><span>Le client n’est pas venu</span></label>`, { submit: 'Annuler le rendez-vous', danger: true });
    S.onSubmit(box, () => status(item.id, box.querySelector('[name=missed]').checked ? 'missed' : 'cancelled'));
  }
  async function status(id, value) {
    await api(`/pwa/agenda/${id}/status`, { method: 'POST', body: JSON.stringify({ status: value }) });
    await load();
    window.dispatchEvent(new Event('whatzabi:agenda'));
  }

  $('agenda').addEventListener('click', (event) => {
    const week = event.target.closest('[data-agenda-week]');
    if (week) return void load(shift(day, Number(week.dataset.agendaWeek)));
    const picked = event.target.closest('[data-agenda-day]');
    if (picked) { day = picked.dataset.agendaDay; render(); $('agendaDays').querySelector('.on')?.focus(); return; }
    void act(event, [...data.items, ...data.requests]);
  });
  /** Boutons d'une carte de rendez-vous, dans l'agenda comme sur l'écran « Aujourd'hui ». */
  async function act(event, items) {
    const button = event.target.closest('[data-do]');
    if (!button) return;
    const id = Number(button.closest('[data-appointment]').dataset.appointment);
    const item = items.find((a) => a.id === id);
    if (!item) return;
    if (button.dataset.do === 'edit') return openForm(item);
    if (button.dataset.do === 'cancel') return confirmCancel(item);
    button.disabled = true;
    try {
      if (button.dataset.do === 'confirmed') {
        await status(id, 'confirmed');
        toast(item.whatsapp ? 'Confirmé. Prévenez le client avec « Écrire sur WhatsApp ».' : 'Rendez-vous confirmé');
        await load(item.starts_at.slice(0, 10));
        return;
      }
      if (item.quote_id && can('sale.price_override')) {
        window.whatzabiQuotes.sell(item.quote_id, () => status(id, 'done'));
      } else if (item.product_id) {
        if (!window.whatzabiExpressFromAppointment(item.product_id, S.customerId(item.customer_name, item.customer_phone))) return;
        await status(id, 'done');
      } else await status(id, 'done');
    } catch (error) { toast(error.message || 'Action impossible.'); } finally { button.disabled = false; }
  }
  $('agendaAdd').addEventListener('click', () => openForm());
  $('agendaHours').addEventListener('click', openHours);
  $('agendaToday').addEventListener('click', () => { void load(today()); });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'agenda') { $('agendaHours').hidden = !can('settings.update'); void S.load().then(() => load()); }
    if (name === 'more') void info();
  };
  window.whatzabiAgenda = { openForm, load, card, act };
})();
