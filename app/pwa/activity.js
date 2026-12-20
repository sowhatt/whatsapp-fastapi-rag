(() => {
  // Journal d'activité : ventes, achats, dépenses, annulations, comptages (lecture seule).
  // Le serveur limite un vendeur à ses propres opérations ; l'écran ne fait qu'afficher.
  if (!$('activityJournal')) return;

  const ICONS = { sale: '🛒', purchase: '📥', expense: '💸', cancellation: '↩️', inventory: '🔢' };
  const FILTERS = [
    ['all', 'Tout'], ['sale', 'Ventes'], ['purchase', 'Achats'],
    ['expense', 'Dépenses'], ['cancellation', 'Annulations'], ['inventory', 'Comptages'],
  ];
  const PAGE = 30;
  let kind = 'all';
  let items = [];
  let hasMore = false;
  let scope = 'all';
  let loading = false;
  let loadedOnce = false;

  function when(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const day = d.toDateString();
    const now = new Date();
    const yest = new Date(now.getTime() - 86400000);
    const hm = d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    if (day === now.toDateString()) return `Aujourd’hui ${hm}`;
    if (day === yest.toDateString()) return `Hier ${hm}`;
    return `${d.toLocaleDateString('fr-FR', { day: '2-digit', month: 'short' })} ${hm}`;
  }

  function rowHtml(i) {
    let amount = '';
    if (i.amount != null) {
      const sign = i.sign > 0 ? '+' : i.sign < 0 ? '−' : '';
      amount = `<strong class="act-amount act-${i.sign > 0 ? 'in' : 'out'}">${sign}${fmt(i.amount)}</strong>`;
    }
    const cancelled = i.kind === 'sale' && i.status === 'cancelled'
      ? ' <span class="inv-badge">annulée</span>' : '';
    const who = i.user_name ? ` · ${esc(i.user_name)}` : '';
    return `<li class="act-row act-${i.kind}">
      <span class="act-icon" aria-hidden="true">${ICONS[i.kind] || '•'}</span>
      <span class="act-main">
        <strong>${esc(i.title)}</strong>${cancelled}
        <small>${esc(i.detail || '')}</small>
        <small class="act-meta">${when(i.at)}${who}</small>
      </span>
      ${amount}
    </li>`;
  }

  function render(error) {
    const chips = FILTERS.map(([k, label]) =>
      `<button type="button" class="act-chip${k === kind ? ' active' : ''}" data-act-kind="${k}" aria-pressed="${k === kind}">${label}</button>`).join('');
    const note = scope === 'own' ? '<p class="muted small">Tu vois uniquement tes propres opérations.</p>' : '';
    let body;
    if (error) body = `<p class="error">${esc(error)}</p>`;
    else if (!items.length && !loading) body = '<p class="muted">Aucune opération pour le moment.</p>';
    else body = `<ul class="act-list">${items.map(rowHtml).join('')}</ul>`;
    const more = hasMore ? `<button type="button" class="ghost" data-act-more ${loading ? 'disabled' : ''}>Voir plus</button>` : '';
    $('activityJournal').innerHTML = `<div class="act-chips">${chips}</div>${note}${body}${more}${loading ? '<p class="muted small">Chargement…</p>' : ''}`;
  }

  async function load(reset) {
    if (loading) return;
    loading = true;
    if (reset) { items = []; hasMore = false; }
    render();
    try {
      const params = new URLSearchParams({ kind, limit: String(PAGE) });
      if (!reset && items.length) params.set('before', items[items.length - 1].at);
      const data = await api(`/pwa/activity/feed?${params}`);
      scope = data.scope || 'all';
      items = reset ? data.items : items.concat(data.items);
      hasMore = !!data.has_more;
      loadedOnce = true;
      loading = false;
      render();
    } catch (e) {
      loading = false;
      render(e.message || 'Impossible de charger l’activité.');
    }
  }

  $('activityJournal').addEventListener('click', (event) => {
    const chip = event.target.closest('[data-act-kind]');
    if (chip) { kind = chip.dataset.actKind; load(true); return; }
    if (event.target.closest('[data-act-more]')) load(false);
  });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'activity' && token && state.merchant) load(true);
  };
  if (!loadedOnce) render();
})();
