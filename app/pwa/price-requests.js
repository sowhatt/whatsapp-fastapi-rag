(() => {
  // Demandes de prix : le gérant ou le propriétaire accepte ou refuse.
  if (!$('priceRequests')) return;
  let lastPending = null;

  const euro = (n) => fmt(Number(n || 0));
  const LABELS = {
    pending: ['En attente', 'warn'], approved: ['Acceptée', ''], rejected: ['Refusée', 'off'],
    used: ['Utilisée', 'off'], expired: ['Expirée', 'off'], cancelled: ['Annulée', 'off'],
  };

  function setBadge(count) {
    const badge = $('morePriceRequestsBadge');
    if (badge) { badge.textContent = String(count); badge.hidden = !count; }
  }

  function render(data) {
    setBadge(data.pending_count);
    $('priceRequestsSummary').textContent = data.pending_count
      ? `${data.pending_count} demande(s) à traiter`
      : 'Aucune demande en attente.';
    $('priceRequestsList').innerHTML = data.items.map((i) => {
      const [label, css] = LABELS[i.status] || [i.status, 'off'];
      const gap = (i.requested_price - i.catalog_price) * i.quantity;
      const actions = i.status === 'pending' ? `
        <div class="express-price-actions">
          <button type="button" data-pr-approve="${i.id}">Accepter</button>
          <button type="button" class="ghost" data-pr-reject="${i.id}">Refuser</button>
        </div>` : '';
      return `
      <div class="staff-card">
        <strong>${esc(i.product)} × ${i.quantity}</strong>
        <span>Catalogue ${euro(i.catalog_price)} → demandé ${euro(i.requested_price)}
          <span class="staff-badge ${css}">${esc(label)}</span>
          ${i.below_cost ? '<span class="staff-badge off">sous le coût</span>' : ''}
        </span>
        <span class="small">${gap < 0 ? 'Rabais' : 'Majoration'} de ${euro(Math.abs(gap))} · ${esc(i.requested_by)}</span>
        <span class="small">Motif : ${esc(i.reason)}</span>
        ${i.decided_by ? `<span class="muted small">Décidé par ${esc(i.decided_by)}</span>` : ''}
        ${actions}
      </div>`;
    }).join('') || '<p class="muted small">Rien à afficher pour le moment.</p>';
  }

  async function load() {
    try {
      const data = await api('/pwa/price-requests');
      if (!data.can_decide) return;
      if (lastPending !== null && data.pending_count > lastPending) {
        toast('Nouvelle demande de prix à valider.');
      }
      lastPending = data.pending_count;
      render(data);
      $('priceRequestsStatus').textContent = '';
    } catch (e) {
      $('priceRequestsStatus').textContent = e?.message || 'Impossible de charger les demandes.';
    }
  }

  async function decide(id, action) {
    try {
      await api(`/pwa/price-requests/${id}/${action}`, { method: 'POST', body: JSON.stringify({}) });
      toast(action === 'approve' ? 'Prix accepté. Le vendeur peut conclure sa vente.' : 'Demande refusée.');
    } catch (e) {
      toast(e?.message || 'Action impossible.');
    }
    await load();
  }

  document.addEventListener('click', (event) => {
    const ok = event.target.closest('[data-pr-approve]');
    const no = event.target.closest('[data-pr-reject]');
    if (ok) void decide(ok.dataset.prApprove, 'approve');
    if (no) void decide(no.dataset.prReject, 'reject');
  });

  // Relevé discret : pastille sur le menu Plus tant que l'app est ouverte.
  setInterval(() => {
    if (document.visibilityState === 'visible' && state?.merchant && can('sale.price_override')) void load();
  }, 20000);

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'priceRequests') void load();
  };
})();
