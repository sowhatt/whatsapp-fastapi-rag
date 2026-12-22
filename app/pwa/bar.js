(() => {
  // Whatzabi Bar B0 : salle, notes de table, ajout hors ligne sans doublon, encaissement.
  // Le serveur reste l'autorité : un ajout est rejoué avec sa clé, il n'est jamais compté deux fois.
  if (!$('bar')) return;
  const QUEUE_KEY = 'whatzabi_bar_queue_v1';
  let enabled = false;
  let floor = null;
  let tab = null;
  let busy = false;
  let memoryQueue = [];
  const picked = new Set();      // lignes cochées pour une division de note
  let splits = [];               // paiements en cours de saisie : [{channel, amount}]
  let payAttempt = null;         // {sig, key} : la même tentative rejouée garde la même clé

  function readQueue() {
    try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); } catch (e) { return memoryQueue; }
  }
  function writeQueue(items) {
    memoryQueue = items;
    try { localStorage.setItem(QUEUE_KEY, JSON.stringify(items)); } catch (e) { /* mémoire seule */ }
  }
  const shopKey = () => String(state.merchant?.shop_id ?? '');
  const queued = (tabId) => readQueue().filter((q) => q.shop === shopKey() && q.tabId === tabId);
  const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `k${Date.now()}${Math.random().toString(16).slice(2)}`);

  async function call(path, options) {
    return api(`/pwa/bar${path}`, options);
  }
  async function guarded(fn) {
    if (busy) return null;
    busy = true;
    try { return await fn(); } catch (e) {
      toast(e.isNetworkError ? 'Pas de réseau. Réessaie dans un instant.' : (e.message || 'Action impossible'));
      return null;
    } finally { busy = false; }
  }

  // --- Envoi des lignes en attente -------------------------------------------------
  async function flush() {
    if (!navigator.onLine || !tab) return;
    const items = queued(tab.id);
    if (!items.length) return;
    try {
      tab = await call(`/tabs/${tab.id}/lines`, {
        method: 'POST',
        body: JSON.stringify({ lines: items.map((q) => ({ key: q.key, product_id: q.product_id, quantity: q.quantity, note: q.note || null })) }),
      });
      const sent = new Set(items.map((q) => q.key));
      writeQueue(readQueue().filter((q) => !sent.has(q.key)));
    } catch (e) {
      if (e.isNetworkError) return;                 // on garde et on réessaiera
      if (e.isHttpError && [401].includes(e.status)) return;
      // Refus du serveur (stock, droits, note fermée) : ces lignes ne passeront jamais telles quelles.
      const sent = new Set(items.map((q) => q.key));
      writeQueue(readQueue().filter((q) => !sent.has(q.key)));
      toast(`Commande refusée : ${e.message}`);
      tab = await call(`/tabs/${tab.id}`).catch(() => tab);
    }
    renderTab();
  }

  // --- Affichage -------------------------------------------------------------------
  function show(view) {
    $('barFloor').hidden = view !== 'floor';
    $('barTab').hidden = view !== 'tab';
    $('barStation').hidden = view !== 'station';
    if (view !== 'station') stopStationPolling();
  }

  let station = null;
  let stationTimer = null;
  function stopStationPolling() { if (stationTimer) { clearInterval(stationTimer); stationTimer = null; } }
  const minutes = (iso) => Math.max(0, Math.round((Date.now() - new Date(String(iso).endsWith('Z') ? iso : iso + 'Z').getTime()) / 60000));

  async function loadTickets() {
    if (!station) return;
    const data = await call(`/tickets?station=${station}`).catch(() => null);
    if (!data) return;
    $('barTickets').innerHTML = data.tickets.map((tk) => {
      const age = minutes(tk.since);
      return `<div class="card stack bar-ticket${age >= 15 ? ' bar-late' : ''}">
        <strong>${esc(tk.table_name)} <small class="muted">${esc(tk.server || '')} · ${age} min</small></strong>
        <ul class="bar-lines">${tk.lines.map((l) => `<li class="bar-line"><span>${l.quantity} × ${esc(l.name)}${l.note ? ` <small>(${esc(l.note)})</small>` : ''}</span>
          <button type="button" class="${l.prep === 'ordered' ? 'ghost' : 'primary'}" data-bar-prep="${l.id}:${l.prep === 'ordered' ? 'preparing' : 'ready'}">${l.prep === 'ordered' ? 'Commencer' : 'Prêt'}</button></li>`).join('')}</ul></div>`;
    }).join('') || '<p class="muted">Rien à préparer.</p>';
  }
  function openStation(which) {
    station = which;
    $('barStationTitle').textContent = which === 'kitchen' ? 'Cuisine' : 'Bar';
    $('barStationForm').hidden = !can('tab.manage');
    $('barStationProduct').innerHTML = (state.products || []).map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join('');
    show('station');
    loadTickets();
    stopStationPolling();
    stationTimer = setInterval(loadTickets, 8000);
  }

  function tabCard(t, name) {
    const mine = t.mine ? '' : ' bar-other';
    return `<button type="button" class="bar-table bar-busy${mine}" data-bar-open="${esc(name)}">
      <strong>${esc(name)}</strong>
      <span>${fmt(t.total)}</span>
      <small>${esc(t.server || '—')}</small>${t.ready ? `<small class="bar-ready">🔔 ${t.ready} prêt(s)</small>` : ''}</button>`;
  }

  function renderFloor() {
    $('barSettings').hidden = !can('settings.update');
    $('barEnabled').checked = enabled;
    $('barTableForm').hidden = !(enabled && can('tab.manage'));
    $('barFloorBody').hidden = !enabled;
    $('barDisabledNote').hidden = enabled;
    if (!enabled || !floor) { $('barTables').innerHTML = ''; return; }
    const zones = new Map();
    floor.tables.forEach((row) => {
      const z = row.zone || 'Salle';
      if (!zones.has(z)) zones.set(z, []);
      zones.get(z).push(row);
    });
    let html = '';
    zones.forEach((rows, zone) => {
      html += `<h3 class="bar-zone">${esc(zone)}</h3><div class="bar-grid">` + rows.map((row) => (
        row.tab ? tabCard(row.tab, row.name)
          : `<button type="button" class="bar-table" data-bar-open="${esc(row.name)}"><strong>${esc(row.name)}</strong><small>Libre</small></button>`
      )).join('') + '</div>';
    });
    if (floor.other_tabs.length) {
      html += '<h3 class="bar-zone">Autres notes</h3><div class="bar-grid">' +
        floor.other_tabs.map((t) => tabCard(t, t.table_name)).join('') + '</div>';
    }
    $('barTables').innerHTML = html || '<p class="muted">Aucune table. Ouvre une note ci-dessous.</p>';
  }

  function productResults() {
    const q = ($('barSearch').value || '').trim().toLowerCase();
    const list = (state.products || []).filter((p) => Number(p.price) > 0 && Number(p.stock) > 0
      && (!q || String(p.name).toLowerCase().includes(q)));
    return list.slice(0, 12);
  }

  function renderResults() {
    $('barResults').innerHTML = productResults().map((p) => `<li>
      <button type="button" data-bar-add="${p.id}"><span>${esc(p.name)}</span><span>${fmt(p.price)}</span></button></li>`).join('')
      || '<li class="muted">Aucun produit.</li>';
  }

  function pickedTotal() {
    return (tab?.lines || []).filter((l) => picked.has(l.id) && !l.voided && !l.paid).reduce((s, l) => s + l.total, 0);
  }
  const dueNow = () => (picked.size ? pickedTotal() : tab.total);
  const sumSplits = () => splits.reduce((s, x) => s + (Number(x.amount) || 0), 0);

  function renderPayPanel() {
    const due = dueNow();
    $('barDue').textContent = `À encaisser : ${fmt(due)}${picked.size ? ' (lignes choisies)' : ''}`;
    $('barSplits').innerHTML = splits.map((s, i) => `<div class="bar-split">
      <select data-bar-split-channel="${i}" aria-label="Moyen de paiement">
        ${[['cash', 'Espèces'], ['mobile_money', 'Mobile Money'], ['card', 'Carte'], ['bank_transfer', 'Virement']].map(([v, l]) => `<option value="${v}"${s.channel === v ? ' selected' : ''}>${l}</option>`).join('')}
      </select>
      <input type="number" inputmode="numeric" min="0" value="${Number(s.amount) || ''}" data-bar-split-amount="${i}" aria-label="Montant">
      ${splits.length > 1 ? `<button type="button" class="ghost" data-bar-split-del="${i}" aria-label="Retirer">✕</button>` : ''}</div>`).join('');
    const left = due - sumSplits();
    $('barSlate').hidden = left <= 0;
    $('barLeft').textContent = left > 0 ? `Reste ${fmt(left)} : mets-le en ardoise sur un client.` : '';
    $('barLeft').classList.toggle('bar-short', left > 0);
    $('barPayGo').disabled = left < 0 || due <= 0 || (left > 0 && !$('barCustomer').value);
    if (left < 0) $('barLeft').textContent = `Trop perçu de ${fmt(-left)}`;
    if (left < 0) { $('barSlate').hidden = false; $('barLeft').classList.add('bar-short'); }
  }

  function openPayPanel() {
    splits = [{ channel: 'cash', amount: dueNow() }];
    payAttempt = null;
    const list = (state.customers || []).slice().sort((a, b) => String(a.name).localeCompare(String(b.name)));
    $('barCustomer').innerHTML = '<option value="">— Client —</option>' + list.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
    $('barPayBox').hidden = true;
    $('barPayPanel').hidden = false;
    renderPayPanel();
  }
  function closePayPanel() {
    $('barPayPanel').hidden = true;
    if (tab) $('barPayBox').hidden = !(tab.status === 'open' && tab.mine);
  }

  function renderTab() {
    if (!tab) return;
    const pending = queued(tab.id);
    const open = tab.status === 'open';
    $('barTabTitle').textContent = tab.table_name;
    $('barTabMeta').textContent = `${tab.server ? `Serveur : ${tab.server}` : 'Sans serveur'}${tab.covers ? ` · ${tab.covers} couverts` : ''}`;
    const canVoid = can('tab.manage') && open;
    const pickable = open && tab.mine;
    const lines = tab.lines.map((l) => `<li class="bar-line${l.voided ? ' bar-voided' : ''}${l.paid ? ' bar-paid' : ''}">
      ${pickable && !l.voided && !l.paid ? `<input type="checkbox" data-bar-pick="${l.id}" aria-label="Choisir ${esc(l.name)}"${picked.has(l.id) ? ' checked' : ''}>` : ''}
      <span>${l.paid ? '✔ ' : ''}${l.prep === 'ready' && !l.paid ? '<b class="bar-ready">🔔 prêt</b> ' : ''}${l.prep === 'served' && !l.paid ? '✓ servi ' : ''}${l.quantity} × ${esc(l.name)}${l.note ? ` <small>(${esc(l.note)})</small>` : ''}${l.voided ? ` <small>annulée : ${esc(l.void_reason || '')}</small>` : ''}</span>
      <span>${fmt(l.total)}</span>
      ${canVoid && !l.voided && !l.paid ? `<button type="button" class="ghost" data-bar-void="${l.id}" aria-label="Annuler ${esc(l.name)}">✕</button>` : ''}</li>`).join('');
    const waiting = pending.map((q) => `<li class="bar-line bar-pending"><span>${q.quantity} × ${esc(q.name)} <small>en attente d'envoi</small></span><span>${fmt(q.price * q.quantity)}</span></li>`).join('');
    $('barLines').innerHTML = lines + waiting || '<li class="muted">Note vide.</li>';
    const pendingTotal = pending.reduce((s, q) => s + q.price * q.quantity, 0);
    $('barTotal').textContent = fmt(tab.total + pendingTotal);
    $('barAddBox').hidden = !open || !tab.mine;
    $('barPayBox').hidden = !open || !tab.mine;
    $('barPay').disabled = pending.length > 0 || tab.total <= 0;
    $('barTransfer').disabled = pending.length > 0 || tab.total <= 0;
    $('barPay').textContent = picked.size ? `Encaisser la sélection (${fmt(pickedTotal())})` : 'Encaisser';
    $('barPickHint').textContent = tab.total > 0 ? 'Coche des lignes pour diviser la note ou les déplacer.' : '';
    $('barPayHint').textContent = pending.length ? 'Des lignes attendent le réseau : envoie-les avant d\'encaisser.' : '';
    $('barServe').hidden = !(open && tab.mine && tab.lines.some((l) => l.prep === 'ready' && !l.voided && !l.paid));
    $('barCancel').hidden = !(open && tab.mine && tab.total === 0 && pending.length === 0);
    $('barSync').hidden = pending.length === 0;
    if (!tab.mine && open) $('barTabMeta').textContent += ' · note d\'un autre serveur (lecture seule)';
    renderResults();
  }

  // --- Actions ----------------------------------------------------------------------
  async function loadSettings() {
    if (!token || !state.merchant || !can('tab.use')) { enabled = false; applyMenu(); return; }
    try { enabled = !!(await call('/settings')).enabled; } catch (e) { if (!e.isNetworkError) enabled = false; }
    applyMenu();
  }

  function applyMenu() {
    const item = $('moreBar');
    if (item) item.hidden = !enabled || barApp;
    const card = $('homeBarCard');
    if (card) card.hidden = !enabled || barApp;
  }

  async function loadFloor() {
    const data = await guarded(() => (enabled ? call('/floor') : null));
    if (data) floor = data;
    loadShift();
    renderFloor();
  }

  async function openTable(name) {
    const data = await guarded(() => call('/tabs', { method: 'POST', body: JSON.stringify({ table_name: name }) }));
    if (!data) return;
    tab = data;
    $('barSearch').value = '';
    show('tab');
    renderTab();
    flush();
  }

  function addProduct(productId) {
    const p = (state.products || []).find((x) => x.id === productId);
    if (!p || !tab) return;
    const qty = Math.max(1, Math.min(999, Number($('barQty').value) || 1));
    const note = ($('barNote').value || '').trim().slice(0, 120);
    writeQueue([...readQueue(), {
      shop: shopKey(), tabId: tab.id, key: newKey(), product_id: p.id, quantity: qty,
      note, name: p.name, price: Number(p.price),
    }]);
    $('barQty').value = '1';
    $('barNote').value = '';
    renderTab();
    flush();
  }

  async function pay() {
    await flush();
    if (queued(tab.id).length) { toast('Des lignes n\'ont pas pu être envoyées.'); return; }
    openPayPanel();
  }

  async function confirmPay() {
    const due = dueNow();
    const clean = splits.filter((s) => Number(s.amount) > 0).map((s) => ({ channel: s.channel, amount: Number(s.amount) }));
    const left = due - clean.reduce((s, x) => s + x.amount, 0);
    const customerId = left > 0 ? Number($('barCustomer').value) || null : null;
    if (left < 0 || (left > 0 && !customerId)) return void renderPayPanel();
    const body = { expected_total: due, splits: clean };
    if (picked.size) body.line_ids = [...picked];
    if (customerId) body.customer_id = customerId;
    const sig = JSON.stringify([tab.id, body]);
    if (!payAttempt || payAttempt.sig !== sig) payAttempt = { sig, key: newKey().replace(/-/g, '').slice(0, 32) };
    body.pay_key = payAttempt.key;
    const what = `${fmt(due)}${left > 0 ? `, dont ${fmt(left)} en ardoise` : ''}`;
    if (!confirm(`Encaisser ${what} pour ${tab.table_name} ?`)) return;
    const data = await guarded(() => call(`/tabs/${tab.id}/pay`, { method: 'POST', body: JSON.stringify(body) }));
    if (!data) { tab = await call(`/tabs/${tab.id}`).catch(() => tab); renderTab(); renderPayPanel(); return; }
    toast(`Encaissé : vente n°${data.sale_number ?? data.sale_id}`);
    picked.clear();
    payAttempt = null;
    closePayPanel();
    if (typeof refresh === 'function') refresh().catch(() => {});  // stock et ventes à jour
    if (data.tab.status === 'open') { tab = data.tab; renderTab(); return; }
    tab = null;
    showTab('bar');
    await backToFloor();
  }

  async function transfer() {
    await flush();
    const to = (prompt(picked.size ? 'Déplacer les lignes choisies vers quelle table ?' : 'Déplacer toute la note vers quelle table ? (si elle est occupée, les notes fusionnent)') || '').trim();
    if (!to) return;
    const body = { to_table: to };
    if (picked.size) body.line_ids = [...picked];
    const data = await guarded(() => call(`/tabs/${tab.id}/transfer`, { method: 'POST', body: JSON.stringify(body) }));
    if (!data) return;
    picked.clear();
    toast(`Déplacé vers ${data.table_name}`);
    if (!picked.size && !body.line_ids) { tab = data; renderTab(); return; }
    tab = await call(`/tabs/${tab.id}`).catch(() => null);
    if (!tab || tab.status !== 'open') return void backToFloor();
    renderTab();
  }

  // --- Clôture de service -----------------------------------------------------------
  async function loadShift() {
    const card = $('barShiftCard');
    $('barStationBtns').hidden = !(enabled && can('tab.use'));
    card.hidden = !(enabled && can('tab.use'));
    if (card.hidden) return;
    const mine = await call('/shift').catch(() => null);
    if (mine) {
      $('barShiftInfo').textContent = mine.payments
        ? `${mine.payments} encaissement(s) · espèces attendues ${fmt(mine.expected_cash)}${mine.credit ? ` · ardoise ${fmt(mine.credit)}` : ''}${mine.voids.count ? ` · ${mine.voids.count} annulation(s)` : ''}`
        : 'Aucun encaissement depuis ta dernière clôture.';
      $('barShiftClose').disabled = !mine.payments && !mine.voids.count;
      $('barShiftClose').dataset.expected = mine.expected_cash;
    }
    const list = await call(`/shifts${can('tab.manage') ? '?pending=true' : ''}`).catch(() => null);
    $('barShiftList').innerHTML = list ? list.shifts.slice(0, 10).map((s) => `<li class="bar-line"><span>${esc(s.server || '—')} : attendu ${fmt(s.expected_cash)}, compté ${fmt(s.counted_cash)}${s.variance ? ` <small class="bar-short">écart ${fmt(s.variance)}${s.variance_reason ? ' — ' + esc(s.variance_reason) : ''}</small>` : ''} <small>${s.review_status === 'pending' ? 'à valider' : s.review_status === 'accepted' ? 'validée' : 'contestée'}</small></span>
      ${can('tab.manage') && s.review_status === 'pending' ? `<button type="button" class="ghost" data-bar-review="${s.id}:1">Valider</button><button type="button" class="ghost" data-bar-review="${s.id}:0">Contester</button>` : ''}</li>`).join('') : '';
  }

  async function closeShift() {
    const expected = Number($('barShiftClose').dataset.expected || 0);
    const raw = prompt(`Espèces comptées dans ta caisse ? (attendu : ${fmt(expected)})`);
    if (raw === null) return;
    const counted = Number(String(raw).replace(/\s/g, ''));
    if (!Number.isFinite(counted) || counted < 0) return void toast('Montant invalide.');
    let reason = null;
    if (counted !== expected) {
      reason = (prompt(`Écart de ${fmt(counted - expected)}. Explique-le :`) || '').trim();
      if (!reason) return void toast('Un écart doit être expliqué.');
    }
    const data = await guarded(() => call('/shift/close', { method: 'POST', body: JSON.stringify({ counted_cash: counted, reason }) }));
    if (data) { toast('Service clôturé. Le gérant va valider.'); await loadShift(); }
  }

  async function backToFloor() {
    tab = null;
    show('floor');
    await loadFloor();
  }

  document.addEventListener('click', async (event) => {
    const t = event.target;
    if (!(t instanceof Element)) return;
    const openBtn = t.closest('[data-bar-open]');
    if (openBtn) return void openTable(openBtn.dataset.barOpen);
    const add = t.closest('[data-bar-add]');
    if (add) return void addProduct(Number(add.dataset.barAdd));
    const voidBtn = t.closest('[data-bar-void]');
    if (voidBtn) {
      const reason = (prompt('Motif de l\'annulation (obligatoire) :') || '').trim();
      if (!reason) return void toast('Indique un motif pour annuler.');
      const data = await guarded(() => call(`/tabs/${tab.id}/lines/${voidBtn.dataset.barVoid}/void`, { method: 'POST', body: JSON.stringify({ reason }) }));
      if (data) { tab = data; renderTab(); }
      return;
    }
    const st = t.closest('[data-bar-station]');
    if (st) return void openStation(st.dataset.barStation);
    if (t.closest('#barStationBack')) { station = null; return void backToFloor(); }
    const prep = t.closest('[data-bar-prep]');
    if (prep) {
      const [id, status] = prep.dataset.barPrep.split(':');
      await guarded(() => call(`/lines/${id}/status`, { method: 'POST', body: JSON.stringify({ status }) }));
      return void loadTickets();
    }
    if (t.closest('#barServe')) {
      const data = await guarded(() => call(`/tabs/${tab.id}/serve`, { method: 'POST' }));
      if (data) { tab = data; renderTab(); }
      return;
    }
    const pick = t.closest('[data-bar-pick]');
    if (pick) {
      const id = Number(pick.dataset.barPick);
      if (pick.checked) picked.add(id); else picked.delete(id);
      return void renderTab();
    }
    const review = t.closest('[data-bar-review]');
    if (review) {
      const [id, ok] = review.dataset.barReview.split(':');
      const note = ok === '1' ? null : (prompt('Pourquoi contestes-tu cet écart ?') || '').trim();
      if (ok !== '1' && !note) return void toast('Indique un motif.');
      const data = await guarded(() => call(`/shifts/${id}/review`, { method: 'POST', body: JSON.stringify({ accept: ok === '1', note }) }));
      if (data) await loadShift();
      return;
    }
    const delSplit = t.closest('[data-bar-split-del]');
    if (delSplit) { splits.splice(Number(delSplit.dataset.barSplitDel), 1); return void renderPayPanel(); }
    if (t.closest('#barAddSplit')) { splits.push({ channel: 'mobile_money', amount: Math.max(0, dueNow() - sumSplits()) }); return void renderPayPanel(); }
    if (t.closest('#barPartsGo')) {
      const n = Math.max(2, Math.min(20, Number($('barParts').value) || 0));
      if (!n) return;
      const due = dueNow();
      const each = Math.floor(due / n);
      splits = Array.from({ length: n }, (_, i) => ({ channel: 'cash', amount: i === n - 1 ? due - each * (n - 1) : each }));
      return void renderPayPanel();
    }
    if (t.closest('#barPayGo')) return void confirmPay();
    if (t.closest('#barPayClose')) return void closePayPanel();
    if (t.closest('#barTransfer')) return void transfer();
    if (t.closest('#barShiftClose')) return void closeShift();
    if (t.closest('#barBack')) { picked.clear(); closePayPanel(); return void backToFloor(); }
    if (t.closest('#barPay')) return void pay();
    if (t.closest('#barSync')) return void flush();
    if (t.closest('#barCancel')) {
      const data = await guarded(() => call(`/tabs/${tab.id}/cancel`, { method: 'POST' }));
      if (data) await backToFloor();
      return;
    }
    if (t.closest('#barRefresh')) return void loadFloor();
  });

  $('barOpenForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const name = $('barOpenName').value.trim();
    if (!name) return;
    $('barOpenName').value = '';
    openTable(name);
  });
  $('barTableForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const name = $('barTableName').value.trim();
    if (!name) return;
    const body = { name, zone: $('barTableZone').value.trim() || null };
    const data = await guarded(() => call('/tables', { method: 'POST', body: JSON.stringify(body) }));
    if (data) { $('barTableName').value = ''; await loadFloor(); }
  });
  $('barEnabled').addEventListener('change', async (event) => {
    const wanted = event.target.checked;
    const data = await guarded(() => call('/settings', { method: 'POST', body: JSON.stringify({ enabled: wanted }) }));
    enabled = data ? !!data.enabled : !wanted;
    applyMenu();
    await loadFloor();
  });
  $('barSearch').addEventListener('input', renderResults);
  $('barSplits').addEventListener('input', (event) => {
    const el = event.target;
    if (el.dataset.barSplitAmount !== undefined) { splits[Number(el.dataset.barSplitAmount)].amount = Number(el.value) || 0; renderPayPanelKeepFocus(); }
  });
  $('barSplits').addEventListener('change', (event) => {
    const el = event.target;
    if (el.dataset.barSplitChannel !== undefined) splits[Number(el.dataset.barSplitChannel)].channel = el.value;
  });
  $('barCustomer').addEventListener('change', renderPayPanel);
  $('barStationForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = Number($('barStationProduct').value);
    const data = await guarded(() => call(`/products/${id}/station`, { method: 'POST', body: JSON.stringify({ station: $('barStationPick').value }) }));
    if (data) toast('Produit classé.');
  });
  // Met à jour le reste sans refaire les champs (sinon le clavier se ferme à chaque chiffre).
  function renderPayPanelKeepFocus() {
    const left = dueNow() - sumSplits();
    $('barSlate').hidden = left <= 0 && left >= 0;
    $('barLeft').textContent = left > 0 ? `Reste ${fmt(left)} : mets-le en ardoise sur un client.` : (left < 0 ? `Trop perçu de ${fmt(-left)}` : '');
    $('barLeft').classList.toggle('bar-short', left !== 0);
    $('barPayGo').disabled = left < 0 || dueNow() <= 0 || (left > 0 && !$('barCustomer').value);
  }
  window.addEventListener('online', flush);

  // Application « Whatzabi Bar » (/auth/bar) : la Salle remplace la Caisse dans la barre du bas
  // et sert de page d'arrivée. Les boutiques classiques (/auth/app) ne sont pas touchées.
  const barApp = document.body.dataset.app === 'bar';
  if (barApp) {
    $('navBarBtn').hidden = false;
    $('navSalesBtn').hidden = true;
  }
  let landed = false;

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    if (barApp && !landed && name === 'dashboard') { landed = true; name = 'bar'; }
    if (name !== 'bar') stopStationPolling();
    baseShowTab(name);
    if (name === 'dashboard') loadSettings();
    if (name === 'bar') { show(tab ? 'tab' : 'floor'); if (tab) renderTab(); else loadFloor(); }
  };
  setTimeout(loadSettings, 1500);
  show('floor');
})();
