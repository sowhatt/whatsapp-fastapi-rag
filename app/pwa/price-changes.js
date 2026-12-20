(() => {
  // Écran « Prix modifiés » : ventes faites à un autre prix que le catalogue.
  if (!$('priceChanges')) return;
  let days = 30;

  const euro = (n) => fmt(Number(n || 0));

  function render(data) {
    $('priceChangesSummary').textContent = data.count
      ? `${data.count} prix modifié(s) sur ${data.days} jours · rabais ${euro(data.total_discount)}`
        + (data.below_cost_count ? ` · ⚠️ ${data.below_cost_count} vente(s) sous le coût` : '')
      : `Aucun prix modifié sur ${data.days} jours.`;
    $('priceChangesByUser').innerHTML = data.by_user.map((u) => `
      <div class="staff-card">
        <strong>${esc(u.author)}</strong>
        <span class="muted small">${u.count} modification(s) · rabais ${euro(u.discount)}${u.increase ? ` · majoration ${euro(u.increase)}` : ''}</span>
      </div>`).join('');
    $('priceChangesList').innerHTML = data.items.map((i) => `
      <div class="staff-card">
        <strong>${esc(i.product)} × ${i.quantity}</strong>
        <span>Catalogue ${euro(i.catalog_price)} → vendu ${euro(i.applied_price)}
          <span class="staff-badge ${i.gap < 0 ? 'warn' : ''}">${i.gap < 0 ? '−' : '+'}${euro(Math.abs(i.gap))}</span>
          ${i.below_cost ? '<span class="staff-badge off">sous le coût</span>' : ''}
        </span>
        <span class="muted small">Vente n°${i.sale_number} · ${esc(fmtSaleDate(i.created_at))} · ${esc(i.author)}${i.approved_by ? ' · validé par ' + esc(i.approved_by) : ''}</span>
        <span class="small">${i.reason ? 'Motif : ' + esc(i.reason) : '<em>Sans motif</em>'}</span>
      </div>`).join('') + (data.truncated ? '<p class="muted small">Seules les 200 plus récentes sont affichées.</p>' : '');
  }

  async function load() {
    $('priceChangesStatus').textContent = 'Chargement…';
    try {
      render(await api(`/pwa/price-changes?days=${days}`));
      $('priceChangesStatus').textContent = '';
    } catch (e) {
      $('priceChangesStatus').textContent = e?.message || 'Impossible de charger les prix modifiés.';
    }
  }

  $('priceChangesPeriod').addEventListener('change', (event) => {
    days = Number(event.target.value) || 30;
    void load();
  });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'priceChanges') void load();
  };
})();
