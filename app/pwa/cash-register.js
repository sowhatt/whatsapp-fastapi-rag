(() => {
  // Ouverture / fermeture de caisse. Les montants attendus sont calculés par le serveur.
  if (!$('cash')) return;
  let current = null; // { required, session, can_review }
  const money = (n) => fmt(n);
  const when = (v) => (v ? new Date(v).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }) : '');
  const sellerBlind = () => !can('report.read'); // le vendeur compte avant de voir le montant attendu

  function renderHomeCard() {
    const card = $('statCashCard');
    if (!card) return;
    card.hidden = !(current && can('cash.open'));
    if (!current) return;
    const s = current.session;
    $('statCash').textContent = s ? 'Ouverte' : 'Fermée';
    $('statCashDetail').textContent = s
      ? (sellerBlind() ? `Depuis ${when(s.opened_at)} ›` : `Attendu ${money(s.expected_cash)} ›`)
      : (current.required ? 'Ouverture obligatoire ›' : 'Touchez pour ouvrir ›');
    card.classList.toggle('home-stat-alert', !s && !!current.required);
  }

  function renderBanner() {
    const banner = $('cashBanner');
    if (!banner) return;
    if (!current || !can('sale.create')) { banner.hidden = true; return; }
    const open = !!current.session;
    if (!open && !current.required) { banner.hidden = true; return; }
    banner.hidden = false;
    banner.classList.toggle('cash-banner-warn', !open);
    $('cashBannerText').textContent = open
      ? `Caisse ouverte depuis ${when(current.session.opened_at)}`
      : 'Caisse fermée — ouvre-la pour vendre';
    $('cashBannerBtn').textContent = open ? 'Caisse' : 'Ouvrir';
    $('cashBannerBtn').hidden = !can('cash.open');
  }

  function row(label, value, cls = '') {
    return `<div class="${cls}"><span>${label}</span><strong>${value}</strong></div>`;
  }

  function renderPanel() {
    if (!current) return;
    const s = current.session;
    $('cashClosedBox').hidden = !!s;
    $('cashOpenBox').hidden = !s;
    $('cashOwnerBox').hidden = !current.can_review;
    $('cashHistoryBox').hidden = !can('report.read');
    $('cashRequiredInput').checked = !!current.required;
    $('cashAutoSendInput').checked = !!current.closing_whatsapp;
    $('cashStatusLine').textContent = s ? `Ouverte depuis ${when(s.opened_at)}${s.opened_by ? ' par ' + s.opened_by : ''}` : 'Fermée';
    if (s) {
      const lines = [row('Fond de caisse', money(s.opening_float)), row('Encaissements espèces', money(s.receipts_cash))];
      if (s.other_income_cash) lines.push(row('Autres entrées', money(s.other_income_cash)));
      if (s.expenses_cash) lines.push(row('Dépenses espèces', '− ' + money(s.expenses_cash)));
      if (s.suppliers_cash) lines.push(row('Paiements fournisseurs', '− ' + money(s.suppliers_cash)));
      if (s.refunds_cash) lines.push(row('Remboursements clients', '− ' + money(s.refunds_cash)));
      if (!sellerBlind()) lines.push(row('Espèces attendues', money(s.expected_cash), 'cash-total'));
      $('cashSummary').innerHTML = lines.join('');
      updateVariance();
    }
  }

  function updateVariance() {
    const s = current?.session;
    const raw = $('cashCountedInput').value;
    const line = $('cashVarianceLine');
    if (!s || raw === '' || sellerBlind()) { line.hidden = true; $('cashReasonWrap').hidden = sellerBlind() ? false : true; return; }
    const diff = Number(raw) - Number(s.expected_cash);
    line.hidden = false;
    line.className = 'cash-variance ' + (diff === 0 ? 'ok' : 'bad');
    line.textContent = diff === 0 ? 'Caisse juste ✓' : `Écart : ${diff > 0 ? '+' : '−'}${money(Math.abs(diff))}`;
    $('cashReasonWrap').hidden = diff === 0;
  }

  async function renderHistory() {
    if (!can('report.read')) return;
    try {
      const rows = await api('/pwa/cash/history');
      $('cashHistoryList').innerHTML = rows.length ? rows.map((r) => {
        const v = r.variance || 0;
        const status = v === 0 ? '<span>Juste ✓</span>'
          : `<span class="bad">Écart ${v > 0 ? '+' : '−'}${money(Math.abs(v))}${r.review_status === 'approved' ? ' · validé' : ' · à valider'}</span>`;
        const reason = v !== 0 && r.variance_reason ? `<small>${esc(r.variance_reason)}</small>` : '';
        const validate = r.review_status === 'pending' && current?.can_review
          ? `<button type="button" class="ghost" data-cash-review="${r.id}">Valider l'écart</button>` : '';
        const resume = `<button type="button" class="ghost" data-cash-closing="${r.id}">Résumé WhatsApp</button>`;
        return `<div class="cash-history-item"><strong>${when(r.opened_at)} → ${when(r.closed_at)}</strong>`
          + `<small>${esc(r.opened_by || '')}${r.closed_by && r.closed_by !== r.opened_by ? ' / ' + esc(r.closed_by) : ''}</small>`
          + `<span>Attendu ${money(r.expected_cash)} · compté ${money(r.counted_cash)}</span>${status}${reason}${validate}${resume}</div>`;
      }).join('') : '<p class="muted">Aucune caisse fermée pour le moment.</p>';
    } catch (e) { /* historique facultatif */ }
  }

  const STATE_TEXT = {
    pending: 'Envoi du résumé au propriétaire en cours…',
    sent: 'Résumé envoyé au propriétaire sur WhatsApp ✓',
    failed: 'L’envoi automatique a échoué.',
    not_configured: 'L’envoi automatique n’est pas encore configuré sur le serveur.',
    skipped: 'Numéro WhatsApp du propriétaire invalide : l’envoi n’a pas pu être fait.',
  };
  let closingTimer = null;
  async function showClosing(sessionId) {
    clearTimeout(closingTimer);
    try {
      const data = await api(`/pwa/cash/${sessionId}/closing`);
      $('cashClosingText').textContent = data.message;
      const link = $('cashClosingLink');
      if (data.whatsapp_url) { link.href = data.whatsapp_url; link.hidden = false; } else { link.hidden = true; }
      const note = data.notification;
      $('cashClosingState').textContent = data.auto_send ? (note ? (STATE_TEXT[note.status] || '') : STATE_TEXT.pending) : '';
      const canResend = !!(note && ['failed', 'not_configured', 'skipped'].includes(note.status) && can('report.read'));
      $('cashClosingResend').hidden = !canResend;
      $('cashClosingResend').dataset.session = String(sessionId);
      $('cashClosingBox').hidden = false;
      $('cashClosingBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (note && note.status === 'pending') closingTimer = setTimeout(() => showClosing(sessionId), 4000);
    } catch (e) { toast(e.message || 'Résumé indisponible'); }
  }
  $('cashClosingResend')?.addEventListener('click', async (event) => {
    const id = event.currentTarget.dataset.session;
    try {
      await api(`/pwa/cash/${id}/closing/send`, { method: 'POST', body: JSON.stringify({}) });
      toast('Nouvel envoi demandé');
      setTimeout(() => showClosing(id), 1500);
    } catch (e) { toast(e.message || 'Envoi impossible'); }
  });
  $('cashClosingHide')?.addEventListener('click', () => { $('cashClosingBox').hidden = true; });

  async function refresh() {
    if (!token || !state.merchant || !can('sale.read')) return;
    try {
      current = await api('/pwa/cash/current');
      window.whatzabiCashState = current;
      renderBanner();
      renderHomeCard();
      renderPanel();
    } catch (e) { /* hors ligne : on ne bloque rien côté écran */ }
  }

  $('cashOpenBtn').addEventListener('click', async () => {
    const value = $('cashOpenFloat').value;
    if (value === '' || Number(value) < 0) { toast('Indiquez les espèces comptées (0 si le tiroir est vide).'); return; }
    try {
      await api('/pwa/cash/open', { method: 'POST', body: JSON.stringify({ opening_float: Number(value), note: $('cashOpenNote').value || null }) });
      $('cashOpenFloat').value = ''; $('cashOpenNote').value = '';
      toast('Caisse ouverte');
      await refresh(); await renderHistory();
    } catch (e) { toast(e.message || 'Ouverture impossible'); }
  });

  $('cashCountedInput').addEventListener('input', updateVariance);

  $('cashCloseBtn').addEventListener('click', async () => {
    const value = $('cashCountedInput').value;
    if (value === '' || Number(value) < 0) { toast('Comptez les espèces du tiroir avant de fermer.'); return; }
    const reason = $('cashReasonInput').value.trim();
    try {
      const result = await api('/pwa/cash/close', { method: 'POST', body: JSON.stringify({ counted_cash: Number(value), reason: reason || null }) });
      $('cashCountedInput').value = ''; $('cashReasonInput').value = '';
      const v = result.variance || 0;
      toast(v === 0 ? 'Caisse fermée : juste ✓' : `Caisse fermée : écart ${v > 0 ? '+' : '−'}${money(Math.abs(v))}`);
      await refresh(); await renderHistory();
      await showClosing(result.id);
    } catch (e) {
      if (/écart/i.test(e.message || '')) $('cashReasonWrap').hidden = false;
      toast(e.message || 'Fermeture impossible');
    }
  });

  $('cashRequiredInput').addEventListener('change', async (event) => {
    const wanted = event.target.checked;
    try {
      await api('/pwa/cash/settings', { method: 'POST', body: JSON.stringify({ required: wanted }) });
      toast(wanted ? 'Ouverture de caisse obligatoire' : 'Ouverture de caisse facultative');
      await refresh();
    } catch (e) { event.target.checked = !wanted; toast(e.message || 'Réglage impossible'); }
  });

  $('cashAutoSendInput').addEventListener('change', async (event) => {
    const wanted = event.target.checked;
    try {
      await api('/pwa/cash/settings', { method: 'POST', body: JSON.stringify({ closing_whatsapp: wanted }) });
      toast(wanted ? 'Résumé de clôture envoyé automatiquement' : 'Envoi automatique désactivé');
      await refresh();
    } catch (e) { event.target.checked = !wanted; toast(e.message || 'Réglage impossible'); }
  });

  document.addEventListener('click', async (event) => {
    const summary = event.target.closest('[data-cash-closing]');
    if (summary) { await showClosing(summary.dataset.cashClosing); return; }
    const review = event.target.closest('[data-cash-review]');
    if (review) {
      try {
        await api(`/pwa/cash/${review.dataset.cashReview}/review`, { method: 'POST', body: JSON.stringify({}) });
        toast('Écart validé'); await renderHistory();
      } catch (e) { toast(e.message || 'Validation impossible'); }
    }
  });

  $('cashBannerBtn').addEventListener('click', () => { showTab('cash'); });

  // Rafraîchit à l'ouverture de l'onglet Caisse ou du panneau Caisse.
  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'sales' || name === 'cash' || name === 'dashboard') void refresh();
    if (name === 'cash') void renderHistory();
  };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
  setTimeout(refresh, 1500);
})();
