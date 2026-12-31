// Whatzabi Services (/auth/metiers) : accueil « Aujourd'hui » et menu du bas des métiers de service.
// Même application, même compte et même stock que /auth/app, où ce fichier ne fait rien.
(() => {
  if (document.body.dataset.app !== 'services') return;
  const S = window.whatzabiServices;
  const nav = document.querySelector('.bottom-nav');
  const home = nav.querySelector('[data-tab="dashboard"]');
  let data = null;
  let sequence = 0;
  let timer = 0;

  const pad = (n) => String(n).padStart(2, '0');
  const phoneDay = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const scope = () => `${state.merchant?.shop_id}:${state.merchant?.user_id}:${state.merchant?.role}`;
  const visible = () => $('today').classList.contains('active');
  const count = (n, one, many) => `${n} ${n > 1 ? many : one}`;
  const walkInLabel = () => (S.desk()?.trade === 'hairdressing' ? 'Cliente sans rendez-vous' : 'Client sans rendez-vous');

  // Le premier onglet devient « Aujourd'hui » ; l'accueil habituel reste ouvert depuis « Plus ».
  home.dataset.tab = 'today';
  home.querySelector('.nav-icon').textContent = '☀';
  home.lastElementChild.textContent = 'Aujourd’hui';
  $('dashboard').classList.remove('active');
  $('today').classList.add('active');
  $('moreMonth').hidden = false;

  function menu() {
    // Métier pas encore connu (démarrage, pas de réseau) : on garde le menu des services.
    const on = !S.desk() || S.active();
    const agenda = on && can('sale.create');
    const counts = can('stock.count');
    $('navAgendaBtn').hidden = !agenda;
    $('navActivityBtn').hidden = agenda || counts;
    $('navInventoryBtn').hidden = agenda || !counts;
    $('moreActivity').hidden = !(agenda || counts);
    $('moreInventory').hidden = !(agenda && counts);
  }

  window.whatzabiServicesMenu = menu;

  function render() {
    menu();
    const known = Boolean(S.desk()), on = S.active();
    $('todayOther').hidden = !known || on;
    $('todayMain').hidden = known && !on;
    if (known && !on) { $('todayTrade').hidden = !can('settings.update'); return; }
    const mine = data?.scope === scope() ? data : null;
    const day = mine?.day || phoneDay();
    const [y, m, d] = day.split('-').map(Number);
    const date = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date(y, m - 1, d));
    $('todayDate').textContent = date.charAt(0).toUpperCase() + date.slice(1);

    const sells = can('sale.create'), quotes = can('sale.price_override');
    $('todayWalkIn').hidden = !sells;
    $('todayWalkIn').querySelector('strong').textContent = walkInLabel();
    $('todayAdd').hidden = !sells;
    $('todayQuote').hidden = !quotes;
    $('todayList').parentElement.hidden = !sells;

    const money = mine?.money;
    $('todayMoney').hidden = !can('report.read');
    const activity = money?.activity;
    $('todaySales').textContent = activity ? fmt(activity.sales_total) : '—';
    $('todayCount').textContent = activity ? count(activity.sales_count, 'vente', 'ventes') : '';
    $('todayPaid').textContent = activity ? fmt(activity.sales_paid) : '—';
    $('todayProfit').textContent = activity?.gross_margin != null ? fmt(activity.gross_margin) : '—';

    const requests = mine?.requests || [];
    $('todayRequests').hidden = !requests.length;
    $('todayRequestList').innerHTML = requests.map((a) => window.whatzabiAgenda.card(a, true)).join('');
    const asked = (mine?.quotes || []).filter((q) => q.status === 'requested').length;
    const accepted = (mine?.quotes || []).filter((q) => q.status === 'accepted').length;
    $('todayQuotes').hidden = !(asked || accepted);
    $('todayQuotesText').textContent = [asked && count(asked, 'demande de devis', 'demandes de devis'),
      accepted && count(accepted, 'devis accepté', 'devis acceptés')].filter(Boolean).join(' · ');

    const items = (mine?.items || []).filter((a) => a.status === 'confirmed');
    const done = (mine?.items || []).filter((a) => a.status === 'done');
    $('todayTitle').textContent = items.length ? count(items.length, 'rendez-vous à venir', 'rendez-vous à venir') : 'Rendez-vous';
    $('todayList').innerHTML = [...items, ...done].map((a) => window.whatzabiAgenda.card(a)).join('')
      || (mine?.items ? '<p class="card muted">Aucun rendez-vous aujourd’hui.</p>' : '');
  }

  async function load() {
    if (!state.merchant?.id || !token || state.offline) return;
    const current = ++sequence, forScope = scope();
    await S.load();
    render();
    if (!S.active()) return;
    const quiet = (promise) => promise.catch((error) => { if (error.isNetworkError || !navigator.onLine) throw error; return null; });
    const agenda = (day) => (can('sale.create') ? quiet(api(`/pwa/agenda?since=${day}&until=${day}`)) : null);
    try {
      let day = phoneDay();
      let [seen, money, quotes] = await Promise.all([
        agenda(day),
        can('report.read') ? quiet(api('/pwa/finance/overview?period=today')) : null,
        can('sale.price_override') ? quiet(api('/pwa/quotes')) : null,
      ]);
      // Téléphone réglé sur un autre fuseau : la journée est celle de la boutique.
      if (seen?.now && seen.now.slice(0, 10) !== day) { day = seen.now.slice(0, 10); seen = await agenda(day); }
      if (current !== sequence || forScope !== scope()) return;
      data = { scope: forScope, day, items: seen?.items, requests: seen?.requests, money, quotes };
      $('todayStatus').textContent = '';
    } catch {
      if (current !== sequence) return;
      $('todayStatus').textContent = 'Pas de réseau. La caisse fonctionne ; les rendez-vous et les gains reviennent avec la connexion.';
    }
    render();
  }
  /** Plusieurs écrans préviennent en même temps : un seul chargement. */
  function soon() {
    render();
    clearTimeout(timer);
    timer = setTimeout(() => { if (visible() && !document.hidden) void load(); }, 150);
  }

  // Sans rendez-vous : choisir le service suffit, la vente s'ouvre avec le bon prix.
  function walkIn() {
    const services = S.list().sort((a, b) => a.name.localeCompare(b.name, 'fr'));
    const create = can('product.create') && can('product.price');
    const box = S.dialog(walkInLabel(), services.length
      ? `<p class="muted field-wide walk-in-help">Touchez le service. Vous pourrez ajouter un produit et le nom dans la caisse.</p>
        ${services.length > 8 ? '<label class="field field-wide"><span>Chercher</span><input type="search" data-walk-search autocomplete="off"></label>' : ''}
        <div class="walk-in-list field-wide">${services.map((p) => `<button type="button" class="walk-in-item" data-walk="${p.id}">
          <span><strong>${esc(p.name)}</strong><small>${S.duration(p.service.duration_minutes)}</small></span>
          <b>${p.service.price_from ? '<small>à partir de</small> ' : ''}${esc(fmt(p.price))}</b></button>`).join('')}</div>`
      : `<p class="field-wide">${create ? 'Ajoutez d’abord un service, avec son prix et sa durée.' : 'Aucun service n’est encore enregistré.'}</p>`,
    { submit: services.length ? 'Vendre seulement un produit' : create ? 'Ajouter un service' : 'Ouvrir la caisse' });
    box.classList.add('walk-in');
    box.querySelector('[type=submit]').classList.toggle('ghost', services.length > 0);
    S.onSubmit(box, () => { showTab(!services.length && create ? 'products' : 'sales'); });
    box.querySelector('[data-walk-search]')?.addEventListener('input', (event) => {
      const wanted = event.target.value.trim().toLowerCase();
      box.querySelectorAll('[data-walk]').forEach((b) => { b.hidden = !b.querySelector('strong').textContent.toLowerCase().includes(wanted); });
    });
    box.addEventListener('click', (event) => {
      const button = event.target.closest('[data-walk]');
      if (!button) return;
      // Déjà au panier ou vente en cours : la caisse l'explique elle-même.
      if (window.whatzabiExpressFromAppointment(Number(button.dataset.walk), null)) box.close();
    });
  }

  $('todayWalkIn').addEventListener('click', walkIn);
  $('todayAdd').addEventListener('click', () => window.whatzabiAgenda.openForm({}, { fresh: true }));
  $('todayQuote').addEventListener('click', () => window.whatzabiQuotes.openForm());
  $('todayQuotes').addEventListener('click', () => showTab('quotes'));
  $('todayTrade').addEventListener('click', () => $('moreSettings').click());
  $('today').addEventListener('click', (event) =>
    void window.whatzabiAgenda.act(event, [...(data?.items || []), ...(data?.requests || [])]));
  let asksMonth = false;
  $('moreMonth').addEventListener('click', () => { asksMonth = true; showTab('dashboard'); });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    // Tout retour à l'accueil mène à « Aujourd'hui », sauf la demande faite depuis « Plus ».
    const target = name === 'dashboard' && !asksMonth ? 'today' : name;
    asksMonth = false;
    baseShowTab(target);
    menu();
    if (target === 'today') soon();
  };
  ['whatzabi:trade', 'whatzabi:agenda'].forEach((name) => window.addEventListener(name, soon));
  document.addEventListener('visibilitychange', () => { if (!document.hidden && visible()) soon(); });
  render();
})();
