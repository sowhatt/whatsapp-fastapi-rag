(() => {
  // Inventaire : liste du jour, comptage produit par produit, validation des écarts.
  // Compter ne modifie jamais le stock : seul un écart approuvé puis appliqué le fait (serveur).
  if (!$('inventory')) return;
  let session = null;
  let busy = false;

  const LABELS = {
    pending: 'À compter', counted: 'Compté', matched: 'Juste ✓', review: 'Écart à revoir',
    approved: 'Écart accepté', rejected: 'Écart refusé', applied: 'Corrigé ✓',
    skipped: 'Passé', not_found: 'Introuvable',
  };
  const signed = (n) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n)}`;

  function counterOnly() { return !can('stock.adjust'); }

  async function call(path, body) {
    if (busy) return null;
    busy = true;
    try {
      return await api(`/pwa/inventory${path}`, { method: 'POST', body: JSON.stringify(body || {}) });
    } catch (e) {
      toast(e.message || 'Action impossible');
      return null;
    } finally { busy = false; }
  }

  function lineHtml(l, status) {
    const open = status === 'COUNTING';
    const done = l.status !== 'pending';
    let right = `<span class="inv-badge inv-${l.status}">${LABELS[l.status] || l.status}</span>`;
    if (l.counted_qty != null) right += ` <strong>${l.counted_qty}</strong>`;
    let extra = '';
    if (session.can_see_numbers && l.variance != null && l.variance !== 0) {
      extra = `<small class="inv-var">Attendu ${l.expected_qty} · écart ${signed(l.variance)}${l.variance_value ? ` (${fmt(Math.abs(l.variance_value))})` : ''}</small>`;
    }
    let actions = '';
    if (open) {
      actions = `<div class="inv-actions">
        <input type="number" inputmode="numeric" min="0" step="1" placeholder="Quantité" data-inv-qty="${l.product_id}" aria-label="Quantité comptée pour ${esc(l.name)}">
        <button type="button" class="primary" data-inv-count="${l.product_id}">Valider</button>
        <button type="button" class="ghost" data-inv-skip="${l.product_id}">Passer</button>
        <button type="button" class="ghost" data-inv-missing="${l.product_id}">Introuvable</button>
      </div>`;
    }
    if (status === 'REVIEW' && l.status === 'review' && !counterOnly()) {
      actions = `<div class="inv-actions">
        <input type="text" maxlength="200" placeholder="Motif (casse, vol, erreur…)" data-inv-reason="${l.id}" aria-label="Motif">
        <button type="button" class="primary" data-inv-approve="${l.id}">Accepter l'écart</button>
        <button type="button" class="ghost" data-inv-reject="${l.id}">Refuser</button>
      </div>`;
    }
    return `<li class="inv-line${done ? ' inv-done' : ''}">
      <div class="inv-line-head"><span>${esc(l.name)}</span><span>${right}</span></div>${extra}${actions}</li>`;
  }

  function render() {
    const start = $('invStart');
    const box = $('invSession');
    start.hidden = !!session;
    box.hidden = !session;
    $('invAdmin').hidden = !can('stock.adjust') || !!session;
    if (!session) return;
    const s = session.summary;
    const counted = (s.total || 0) - (s.pending || 0);
    $('invProgress').textContent = `${counted} / ${s.total} traités`;
    $('invSessionStatus').textContent = {
      COUNTING: 'Comptage en cours', REVIEW: 'Écarts à valider', APPLIED: 'Terminé',
    }[session.status] || session.status;
    $('invList').innerHTML = session.lines.map((l) => lineHtml(l, session.status)).join('');
    $('invFinish').hidden = session.status !== 'COUNTING';
    $('invScanBtn').hidden = session.status !== 'COUNTING';
    const toReview = (s.review || 0) > 0;
    const hasApproved = (s.approved || 0) > 0;
    $('invApply').hidden = !(session.status === 'REVIEW' && !counterOnly() && !toReview && (hasApproved || s.matched || s.rejected));
    $('invApply').textContent = hasApproved ? 'Appliquer les corrections' : 'Clôturer le comptage';
    const note = $('invNote');
    note.hidden = true;
    if (session.status === 'REVIEW' && counterOnly()) {
      note.hidden = false;
      note.textContent = 'Comptage envoyé. Le responsable validera les écarts.';
    }
    if (session.status === 'APPLIED') {
      note.hidden = false;
      note.textContent = session.self_approved ? 'Terminé. Les écarts ont été validés par la personne qui a compté.' : 'Terminé. Le stock est à jour.';
    }
  }

  async function startDaily() {
    const data = await call('/daily');
    if (data) { session = data; render(); }
  }

  async function startFull(kind) {
    const label = kind === 'baseline' ? 'un comptage de départ de tous les produits' : 'un comptage complet';
    if (!confirm(`Lancer ${label} ? Le stock ne bouge qu'après ta validation.`)) return;
    const data = await call('/sessions', { kind, mode: 'staff', blind: true });
    if (data) { session = data; render(); }
  }

  async function countLine(productId, status) {
    let qty = null;
    if (status === 'counted') {
      const input = document.querySelector(`[data-inv-qty="${productId}"]`);
      if (!input || input.value === '' || Number(input.value) < 0) { toast('Indique la quantité comptée (0 si rien).'); return; }
      qty = Number(input.value);
    }
    const data = await call(`/sessions/${session.id}/count`, { product_id: productId, counted_qty: qty, status });
    if (data) { session = data; render(); }
  }

  document.addEventListener('click', async (event) => {
    const t = event.target;
    if (!(t instanceof Element)) return;
    if (t.closest('#invStartBtn')) return void startDaily();
    if (t.closest('#invFullBtn')) return void startFull('full');
    if (t.closest('#invBaselineBtn')) return void startFull('baseline');
    if (t.closest('#invFinish')) {
      const data = await call(`/sessions/${session.id}/reconcile`);
      if (data) { session = data; render(); }
      return;
    }
    if (t.closest('#invApply')) {
      const data = await call(`/sessions/${session.id}/apply`);
      if (data) {
        session = data; render();
        toast(data.adjustments_applied ? `${data.adjustments_applied} correction(s) appliquée(s)` : 'Comptage clôturé');
      }
      return;
    }
    const c = t.closest('[data-inv-count]');
    if (c) return void countLine(Number(c.dataset.invCount), 'counted');
    const sk = t.closest('[data-inv-skip]');
    if (sk) return void countLine(Number(sk.dataset.invSkip), 'skipped');
    const mi = t.closest('[data-inv-missing]');
    if (mi) return void countLine(Number(mi.dataset.invMissing), 'not_found');
    const ap = t.closest('[data-inv-approve]');
    const rj = t.closest('[data-inv-reject]');
    if (ap || rj) {
      const id = Number(ap ? ap.dataset.invApprove : rj.dataset.invReject);
      const reason = (document.querySelector(`[data-inv-reason="${id}"]`)?.value || '').trim();
      if (ap && !reason) { toast('Indique un motif pour accepter cet écart.'); return; }
      const data = await call(`/lines/${id}/review`, { approve: !!ap, reason: reason || null });
      if (data) { session = data; render(); }
    }
  });

  // Scanner : le code-barres ouvre la ligne du produit dans la liste en cours.
  // Un produit qui n'est pas dans la liste n'est jamais ajouté : le tirage reste celui du serveur.
  window.whatzabiInventoryScanned = function (productId, name) {
    if (!session || session.status !== 'COUNTING') return;
    const line = session.lines.find((l) => l.product_id === productId);
    if (!line) { toast(`${name} n'est pas dans la liste de ce comptage.`); return; }
    if (line.status !== 'pending') toast(`${name} est déjà traité. Tu peux le recompter ci-dessous.`);
    showTab('inventory');
    render();
    const input = document.querySelector(`[data-inv-qty="${productId}"]`);
    if (input) {
      input.scrollIntoView({ block: 'center', behavior: 'smooth' });
      input.focus();
    }
  };
  $('invScanBtn').addEventListener('click', () => {
    if (typeof window.whatzabiStartInventoryBarcodeScan !== 'function') { toast('Scanner indisponible.'); return; }
    window.whatzabiStartInventoryBarcodeScan();
  });

  function renderHomeCard() {
    // Qui peut compter : l'onglet Inventaire prend la place d'Activité dans la barre du bas,
    // et Activité reste accessible depuis le menu Plus.
    const canCount = !!(token && state.merchant && can('stock.count'));
    const navInv = $('navInventoryBtn');
    const navAct = $('navActivityBtn');
    const moreAct = $('moreActivity');
    if (navInv) navInv.hidden = !canCount;
    if (navAct) navAct.hidden = canCount;
    if (moreAct) moreAct.hidden = !canCount;
    window.whatzabiServicesMenu?.(); // Whatzabi Services a son propre menu du bas
  }

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'dashboard') renderHomeCard();
    if (name === 'inventory') render();
  };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) renderHomeCard(); });
  setTimeout(renderHomeCard, 1500);
  render();
})();
