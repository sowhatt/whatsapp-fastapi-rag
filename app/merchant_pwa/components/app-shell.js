import {el, icon} from './ui.js';
import {state} from '../store.js';
import {applyTheme} from '../theme.js';
export function showNetwork() {
  document.querySelectorAll('.network, .offline').forEach(node => { node.hidden = navigator.onLine; });
}
export function shell(bootstrap, selected) {
  const nav = bootstrap?.navigation || [];
  const merchant = bootstrap?.merchant;
  const pending = bootstrap?.pending_orders || 0;
  if (merchant) applyTheme(merchant.theme);
  function link(item) {
    return el('a', {href:item.href, class:`nav-link ${item.key === selected ? 'active' : ''} ${item.enabled ? '' : 'inactive'}`,
      'aria-current':item.key === selected ? 'page' : null}, icon(item.key), el('span', {}, item.label),
      item.key === 'orders' && pending ? el('span', {class:'nav-count'}, String(pending), el('span', {class:'sr-only'}, ' à confirmer')) : null,
      item.enabled ? null : el('span', {class:'sr-only'}, ' — Module non activé'));
  }
  const brand = el('a', {class:'brand', href:'/merchant'}, el('span', {class:'brand-mark'}, 'w'), el('span', {}, 'Whatzabi', el('small', {}, 'ESPACE COMMERÇANT')));
  const side = el('aside', {class:'sidebar'}, brand, el('div', {class:'workspace-label'}, 'VOTRE BOUTIQUE'),
    el('nav', {'aria-label':'Navigation principale'}, nav.filter(n => n.key !== 'more').map(link)),
    merchant?.is_public ? el('a', {class:'side-note nav-link', href:merchant.public_url, target:'_blank', rel:'noopener'}, 'Voir ma boutique ↗') : null);
  const unread = bootstrap?.notifications.unread_count ?? 0;
  const badge = unread ? el('span', {class:'badge'}, String(unread)) : null;
  const header = el('header', {class:'topbar'},
    el('a', {class:'identity', href:'/merchant/module/profile'}, el('span', {class:'monogram'}, merchant?.logo_url ? el('img', {src:merchant.logo_url, alt:''}) : merchant?.monogram || 'W'),
      el('span', {}, el('strong', {}, merchant?.display_name || 'Whatzabi'), el('small', {}, 'Espace commerçant'))),
    el('div', {class:'header-actions'}, el('span', {class:'network', hidden:navigator.onLine ? '' : null}, 'Hors ligne'),
      bootstrap?.pwa.push_enabled || nav.some(n => n.key === 'notifications' && n.enabled) ? el('a', {class:'notification-link', href:'/merchant/notifications', 'aria-label':unread ? `Notifications : ${unread} non lues` : 'Notifications'}, icon('notifications'), badge) : null,
      state.installPrompt ? el('button', {class:'install', onclick:async () => { await state.installPrompt.prompt(); state.installPrompt = null; window.dispatchEvent(new Event('merchant-refresh')); }}, 'Installer') : null));
  const content = el('main', {id:'content', tabindex:'-1'});
  const offline = el('div', {class:'offline', role:'status', hidden:navigator.onLine ? '' : null}, 'Vous êtes hors ligne. Les commandes, notifications et modifications sont indisponibles.');
  const bottom = el('nav', {class:'bottom-nav', 'aria-label':'Navigation mobile'}, nav.filter(n => n.mobile && n.enabled).map(link));
  const app = el('div', {class:'layout'}, side, el('div', {class:'workspace'}, header, offline, content), bottom);
  document.querySelector('#app').replaceChildren(app);
  return content;
}
