// Whatzabi Service (/auth/metiers) : l'accueil de Whatzabi vente, avec les rendez-vous, les devis
// et le client sans rendez-vous. Dans /auth/app, ce fichier ne fait rien.
(() => {
  if (document.body.dataset.app !== 'services') return;
  const S = window.whatzabiServices;
  const D = window.whatzabiDeliveries;
  const home = $('dashboard');
  const greeting = home.querySelector('.home-hero p');
  const usualGreeting = greeting.textContent;
  let data = null;
  let sequence = 0;
  let timer = 0;

  const pad = (n) => String(n).padStart(2, '0');
  const phoneDay = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const scope = () => `${state.merchant?.shop_id}:${state.merchant?.user_id}:${state.merchant?.role}`;
  const visible = () => home.classList.contains('active');
  const count = (n, one, many) => `${n} ${n > 1 ? many : one}`;
  const walkInLabel = () => (S.desk()?.trade === 'hairdressing' ? 'Cliente sans rendez-vous' : 'Client sans rendez-vous');

  // Même accueil que la vente : on y ajoute seulement ce qui est propre au service.
  home.querySelector('.home-hero').after($('servicesOther'), $('servicesWalkIn'));
  home.querySelector('.home-stats').prepend($('statAppointmentsCard'), $('statQuotesCard'));
  home.querySelector('.home-actions').closest('.home-section').before($('servicesRequests'), $('servicesDay'));
  const eyebrow = home.querySelector('.home-hero .eyebrow');
  const usualEyebrow = eyebrow.textContent;
  home.querySelector('.home-hero').after($('servicesAlert'));
  /** Couture : les tenues à livrer et la nouvelle commande d'abord. Ailleurs : le client qui attend. */
  function order(jobs) {
    const [first, last] = jobs ? [$('servicesDeliveries'), $('servicesWalkIn')] : [$('servicesWalkIn'), $('servicesDeliveries')];
    $('servicesWalkIn').classList.toggle('second', jobs);
    const before = jobs ? $('servicesAlert') : $('servicesOther');
    if (jobs ? first.nextElementSibling !== before : before.nextElementSibling !== first) {
      if (jobs) before.before(first); else before.after(first);
    }
    const anchor = jobs ? $('servicesOther') : first;
    if (anchor.nextElementSibling !== last) anchor.after(last);
  }
  $('quickAddSale').after($('quickAppointment'), $('quickQuote'));
  $('quickAddSale').parentElement.append($('quickCatalog'), $('quickOnline'));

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
    const on = S.active(), sells = on && can('sale.create'), quotes = on && can('sale.price_override');
    $('servicesOther').hidden = !S.desk() || on;
    $('servicesTrade').hidden = !can('settings.update');
    for (const id of ['servicesWalkIn', 'statAppointmentsCard', 'servicesDay', 'quickAppointment']) $(id).hidden = !sells;
    for (const id of ['statQuotesCard', 'quickQuote']) $(id).hidden = !quotes;
    $('quickCatalog').hidden = !on || $('moreProducts').hidden;
    $('quickOnline').hidden = !on || !window.whatzabiOnlineShop?.available();
    $('servicesWalkIn').querySelector('strong').textContent = walkInLabel();
    // Le métier choisi se lit sur l'accueil : c'est lui qui décide des écrans.
    eyebrow.textContent = on ? `${usualEyebrow} · ${S.trade().label}` : usualEyebrow;

    const mine = data?.scope === scope() ? data : null;
    const today = on && can('report.read') ? mine?.money?.activity : null;
    greeting.textContent = today
      ? `Aujourd’hui : ${fmt(today.sales_total)}, ${count(today.sales_count, 'vente', 'ventes')}` : usualGreeting;

    const requests = mine?.requests || [];
    const items = (mine?.items || []).filter((a) => a.status === 'confirmed');
    const done = (mine?.items || []).filter((a) => a.status === 'done');
    $('statAppointments').textContent = mine?.items ? String(items.length + done.length) : '—';
    $('statAppointmentsInfo').textContent = requests.length ? `Aujourd’hui · ${requests.length} à confirmer ›` : 'Aujourd’hui ›';
    const asked = (mine?.quotes || []).filter((q) => q.status === 'requested').length;
    const accepted = (mine?.quotes || []).filter((q) => q.status === 'accepted' && !(q.stage && D.active())).length;
    const drafts = (mine?.quotes || []).filter((q) => q.status === 'draft').length;
    $('statQuotes').textContent = mine?.quotes ? String(asked + accepted + drafts) : '—';
    $('statQuotesInfo').textContent = `${[asked && count(asked, 'demande', 'demandes'),
      accepted && count(accepted, 'accepté', 'acceptés')].filter(Boolean).join(' · ') || 'Voir les devis'} ›`;

    const jobs = D.active();
    $('servicesDeliveries').hidden = !jobs;
    order(Boolean(jobs));
    if (jobs) {
      $('servicesDeliveriesTitle').textContent = D.title();
      $('servicesDeliveriesInfo').textContent = mine ? D.summary() : '';
      $('servicesDeliveriesList').innerHTML = mine ? D.html(true) : '';
    }
    void alertCard(on);

    // Une demande peut être pour un autre jour : elle a sa propre liste.
    $('servicesRequests').hidden = !sells || !requests.length;
    $('servicesRequestList').innerHTML = requests.map((a) => window.whatzabiAgenda.card(a, true)).join('');
    $('servicesList').innerHTML = [...items, ...done].map((a) => window.whatzabiAgenda.card(a)).join('')
      || (mine?.items ? '<p class="card muted">Aucun rendez-vous aujourd’hui.</p>' : '');
  }

  /** Une réservation sans sonnerie est une cliente perdue : on propose l'alerte tant qu'elle n'est pas activée. */
  async function alertCard(on) {
    const box = $('servicesAlert'), later = 'whatzabi:alerte-plus-tard';
    let wait = 0;
    try { wait = Number(localStorage.getItem(later)) || 0; } catch { /* mémoire du navigateur fermée */ }
    const state = on && can('sale.price_override') && Date.now() > wait ? await window.whatzabiPush?.state() : null;
    box.hidden = !['off', 'install'].includes(state);
    $('servicesAlertOn').hidden = state !== 'off';
    $('servicesAlertText').textContent = state === 'install'
      ? 'Sur iPhone, ajoutez d’abord Whatzabi Service à l’écran d’accueil : touchez « Partager », puis « Sur l’écran d’accueil ». Ouvrez-le ensuite depuis son icône.'
      : 'Votre téléphone sonne dès qu’une réservation ou une demande de devis arrive de votre page.';
  }
  $('servicesAlertOn').addEventListener('click', async (event) => {
    event.currentTarget.disabled = true;
    const said = await window.whatzabiPush.toggle();
    $('servicesAlertOn').disabled = false;
    await alertCard(S.active());
    toast(await window.whatzabiPush.state() === 'on' ? 'Alertes activées sur ce téléphone' : said || 'Alertes non activées');
  });
  $('servicesAlertLater').addEventListener('click', () => {
    try { localStorage.setItem('whatzabi:alerte-plus-tard', String(Date.now() + 3 * 86400000)); } catch { /* idem */ }
    $('servicesAlert').hidden = true;
  });

  async function load() {
    if (!state.merchant?.id || !token || state.offline) return;
    const current = ++sequence, forScope = scope();
    await S.check();
    render();
    if (!S.active()) return;
    window.whatzabiOnlineShop?.check();
    const quiet = (promise) => promise.catch((error) => { if (error.isNetworkError || !navigator.onLine) throw error; return null; });
    const agenda = (day) => (can('sale.create') ? quiet(api(`/pwa/agenda?since=${day}&until=${day}`)) : null);
    try {
      let day = phoneDay();
      let [seen, money, quotes] = await Promise.all([
        agenda(day),
        can('report.read') ? quiet(api('/pwa/finance/overview?period=today')) : null,
        can('sale.price_override') ? quiet(api('/pwa/quotes')) : null,
        quiet(D.load()),
      ]);
      // Téléphone réglé sur un autre fuseau : la journée est celle de la boutique.
      if (seen?.now && seen.now.slice(0, 10) !== day) { day = seen.now.slice(0, 10); seen = await agenda(day); }
      if (current !== sequence || forScope !== scope()) return;
      data = { scope: forScope, day, items: seen?.items, requests: seen?.requests, money, quotes };
      $('servicesStatus').textContent = '';
    } catch {
      if (current !== sequence) return;
      $('servicesStatus').textContent = 'Pas de réseau. La caisse fonctionne ; les rendez-vous reviennent avec la connexion.';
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

  $('servicesWalkIn').addEventListener('click', walkIn);
  $('quickAppointment').addEventListener('click', () => window.whatzabiAgenda.openForm({}, { fresh: true }));
  $('servicesDeliveriesList').addEventListener('click', (event) => void D.act(event));
  $('servicesDeliveriesAll').addEventListener('click', () => window.whatzabiQuotes.show('deliver'));
  $('servicesDeliveriesAdd').addEventListener('click', () => window.whatzabiQuotes.openForm(null, { order: true }));
  $('quickQuote').addEventListener('click', () => window.whatzabiQuotes.openForm());
  $('quickOnline').addEventListener('click', () => showTab('onlineShop'));
  window.addEventListener('whatzabi:online', () => { if (visible()) render(); });
  $('statQuotesCard').addEventListener('click', () => showTab('quotes'));
  for (const id of ['statAppointmentsCard', 'servicesAgenda']) $(id).addEventListener('click', () => showTab('agenda'));
  $('servicesTrade').addEventListener('click', () => $('moreSettings').click());
  for (const id of ['servicesList', 'servicesRequestList']) $(id).addEventListener('click', (event) =>
    void window.whatzabiAgenda.act(event, [...(data?.items || []), ...(data?.requests || [])]));

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    menu();
    if (name === 'dashboard') soon();
  };
  ['whatzabi:trade', 'whatzabi:agenda', 'whatzabi:deliveries'].forEach((name) => window.addEventListener(name, soon));
  document.addEventListener('visibilitychange', () => { if (!document.hidden && visible()) soon(); });
  render();
})();
