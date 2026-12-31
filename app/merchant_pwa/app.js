import {api} from './api.js';
import {state, clearState, isHeld, releaseAll} from './store.js';
import {startRouter, activeModule} from './router.js';
import {shell, showNetwork} from './components/app-shell.js';
import {el, errorState} from './components/ui.js';
import {home} from './views/home.js';
import {orders, orderFilter} from './views/orders.js';
import {customersView, customerView} from './views/customers.js';
import {notifications} from './views/notifications.js';
import {catalogView} from './views/catalog.js';
import {stockView} from './views/stock.js';
import {shopSettingsView} from './views/shop-settings.js';
import {galleryView} from './views/gallery.js';
import {moduleView} from './views/module-placeholder.js';
let revision = 0;
let updateReady = false;
async function render() {
  if (updateReady) { location.reload(); return; }
  const current = ++revision;
  releaseAll();
  let content = shell(null);
  content.replaceChildren(el('p', {role:'status'}, 'Chargement de votre boutique…'), el('div', {class:'skeleton'}));
  try {
    // Revalidate identity on each route and resume. Never reuse another session's data.
    const bootstrap = await api('/bootstrap');
    if (current !== revision) return;
    state.bootstrap = bootstrap;
    const module = activeModule(bootstrap);
    content = shell(bootstrap, module?.key);
    content.setAttribute('aria-busy', 'true');
    content.replaceChildren(el('div', {class:'skeleton', role:'status', 'aria-label':'Chargement'}));
    let view;
    if (module?.enabled && module.key === 'home') view = home(bootstrap, await api('/dashboard'));
    else if (module?.enabled && module.key === 'orders') {
      const params = new URLSearchParams(location.search);
      const id = params.get('order_id');
      const page = Math.max(0, Math.min(10000, Number.parseInt(params.get('page') || '0') || 0));
      const filter = orderFilter(params.get('status'));
      const query = id ? `?order_id=${encodeURIComponent(id)}` : `?limit=25&offset=${page*25}&status=${filter}`;
      view = orders(await api(`/orders${query}`), page, !!id, filter);
    } else if (module?.enabled && module.key === 'catalog') {
      const params = new URLSearchParams(location.search);
      view = catalogView(await api('/catalog'), Number(params.get('product')) || null, params.get('filtre'));
    }
    else if (module?.enabled && module.key === 'stock') view = stockView(await api('/catalog'));
    else if (module?.enabled && module.key === 'customers') {
      const client = Number(new URLSearchParams(location.search).get('client')) || null;
      view = client ? customerView(await api(`/customers?client=${client}`)) : customersView(await api('/customers'));
    } else if (module?.enabled && module.key === 'notifications') view = notifications(await api('/notifications'), render);
    else if (module?.enabled && module.key === 'gallery') view = galleryView(await api('/gallery'));
    else if (module?.enabled && module.key === 'profile') view = shopSettingsView(await api('/store'));
    else view = moduleView(module, bootstrap);
    if (current !== revision) return;
    content.replaceChildren(view); content.removeAttribute('aria-busy');
    document.title = `${module?.label || 'Espace commerçant'} — Whatzabi`;
    content.focus({preventScroll:true}); window.scrollTo(0,0);
    content.querySelector('.catalog-row.asked')?.scrollIntoView({block:'center'});
  } catch (error) {
    if (current !== revision) return;
    if (error.status === 401 || !navigator.onLine) { clearState(); content = shell(null); }
    content.removeAttribute('aria-busy'); content.replaceChildren(errorState(error, render));
  }
}
// Retour sur l'application pendant un travail en cours : on revérifie l'identité sans effacer la saisie.
// Une session terminée passe par « merchant-session-ended » ; une autre boutique recharge tout.
async function resume() {
  if (!isHeld()) { render(); return; }
  const current = revision; const before = state.bootstrap?.merchant;
  try {
    const {merchant} = await api('/bootstrap');
    if (current === revision && (merchant.display_name !== before?.display_name || merchant.business_type !== before?.business_type)) render();
  } catch { /* réseau absent : la saisie reste affichée */ }
}
window.addEventListener('merchant-session-ended', () => {
  ++revision; releaseAll();
  clearState();
  shell(null).replaceChildren(errorState({status:401}, render));
});
window.addEventListener('merchant-refresh', render);
window.addEventListener('beforeinstallprompt', event => { event.preventDefault(); state.installPrompt = event; if (!isHeld()) render(); });
window.addEventListener('appinstalled', () => { state.installPrompt = null; if (!isHeld()) render(); });
window.addEventListener('offline', () => { showNetwork(); if (!isHeld()) { clearState(); render(); } });
window.addEventListener('online', () => { showNetwork(); resume(); });
window.addEventListener('pageshow', event => { if (event.persisted) { if (isHeld()) resume(); else { clearState(); render(); } } });
document.addEventListener('visibilitychange', () => { if (!document.hidden) resume(); else if (!isHeld()) { ++revision; clearState(); shell(null); } });
// Nouvelle version installée : on l'affiche tout de suite, sauf si une saisie est en cours (alors au prochain écran).
// À la toute première visite, il n'y a rien à remplacer.
if (navigator.serviceWorker?.controller) navigator.serviceWorker.addEventListener('controllerchange', () => { updateReady = true; if (!isHeld() && !document.activeElement?.matches('input,textarea,select')) location.reload(); });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/merchant/service-worker.js', {scope:'/merchant', updateViaCache:'none'}).catch(() => {});
// Une application laissée ouverte en arrière-plan ne se recharge pas : on cherche la nouvelle version à chaque retour.
document.addEventListener('visibilitychange', () => { if (!document.hidden) navigator.serviceWorker?.getRegistration('/merchant').then(found => found?.update()).catch(() => {}); });
startRouter(render); render();
