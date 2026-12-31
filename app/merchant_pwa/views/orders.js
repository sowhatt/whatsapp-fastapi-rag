import {CONFIRM, el, empty, money, orderCards, orderDate, statusPill} from '../components/ui.js';
import {api} from '../api.js';
const FILTERS = [['todo', 'À traiter'], ['pending', 'À confirmer'], ['confirmed', 'À préparer'], ['preparing', 'En préparation'], ['ready', 'Prêtes'], ['payment', 'À encaisser'], ['done', 'Terminées']];
export const DEFAULT_FILTER = 'todo';
export const orderFilter = value => FILTERS.some(([key]) => key === value) ? value : DEFAULT_FILTER;
const refresh = () => window.dispatchEvent(new Event('merchant-refresh'));

function actions(order) {
  const feedback = el('p', {role:'alert', class:'form-error'});
  const run = (task, ask) => async event => {
    if (ask && !window.confirm(ask)) return;
    const button = event.currentTarget; button.disabled = true;
    try { await task(); refresh(); } catch (error) { feedback.textContent = error.message; button.disabled = false; }
  };
  const patch = (path, status) => () => api(path, {method:'PATCH', body:JSON.stringify({status})});
  const revalidate = order.needs_revalidation ? [
    el('p', {class:'muted'}, 'Le stock réservé pour cette commande a expiré. Revalidez-le pour pouvoir la confirmer.'),
    el('button', {type:'button', class:'primary', onclick:run(() => api(`/orders/${order.id}/revalidate`, {method:'POST', body:'{}'}))}, 'Revalider le stock')] : [];
  const next = (order.actions || []).map((a, i) => el('button', {type:'button', class:a.status === 'cancelled' ? 'link-danger' : i === 0 ? 'primary' : 'secondary',
    onclick:run(patch(`/orders/${order.id}/status`, a.status), CONFIRM[a.status])}, a.label));
  const pay = (order.payment_actions || []).map(a => el('button', {type:'button', class:'secondary', onclick:run(patch(`/orders/${order.id}/payment`, a.status))}, a.label));
  if (!revalidate.length && !next.length && !pay.length) return null;
  return el('section', {class:'panel'}, el('h2', {}, 'Étape suivante'), ...revalidate, ...next, ...pay, feedback);
}

function detail(order) {
  return el('section', {class:'order-detail'}, el('a', {href:'/merchant/orders', class:'back'}, '← Toutes les commandes'),
    el('div', {class:'order-head'}, el('div', {}, el('h1', {}, order.customer?.name || order.reference),
      el('p', {}, `${order.reference} · reçue le ${orderDate(order.created_at)}`)), statusPill(order)),
    actions(order),
    el('section', {class:'panel'}, el('h2', {}, 'Articles'), order.items.length ? el('ul', {class:'lines'},
      order.items.map(i => el('li', {}, el('span', {}, `${i.quantity} × ${i.name}`), el('span', {}, money(i.line_total, order.currency)))),
      el('li', {class:'sum'}, el('span', {}, 'Total'), el('span', {}, money(order.total, order.currency)))) : el('p', {class:'muted'}, 'Le détail des articles n’est pas disponible.')),
    order.customer ? el('section', {class:'panel'}, el('h2', {}, 'Client et remise'), el('dl', {class:'facts'},
      el('div', {}, el('dt', {}, 'Téléphone'), el('dd', {}, order.customer.phone)),
      el('div', {}, el('dt', {}, order.delivery.address ? 'Livraison' : 'Remise'), el('dd', {}, order.delivery.address || order.delivery.label)),
      el('div', {}, el('dt', {}, 'Paiement'), el('dd', {}, order.payment_label)),
      order.notes ? el('div', {}, el('dt', {}, 'Note'), el('dd', {}, order.notes)) : null),
      el('div', {class:'contact-row'},
        order.whatsapp_url ? el('a', {href:order.whatsapp_url, class:'chat', target:'_blank', rel:'noopener noreferrer'}, 'Écrire sur WhatsApp') : null,
        el('a', {class:'secondary', href:`tel:${order.customer.phone.replace(/[^+0-9]/g, '')}`}, 'Appeler'),
        el('a', {class:'secondary', href:`/merchant/module/customers?client=${order.id}`}, 'Ses commandes'))) : null);
}

export function orders(data, page, isDetail, filter = DEFAULT_FILTER) {
  if (isDetail) return detail(data.items[0]);
  const link = n => `/merchant/orders?status=${filter}&page=${n}`;
  const nothing = filter === 'todo' ? empty('Rien à traiter', 'Vos nouvelles commandes apparaîtront ici.') : empty('Aucune commande ici', 'Choisissez une autre étape pour voir vos commandes.');
  return el('section', {}, el('h1', {}, 'Commandes'),
    el('nav', {class:'chips', 'aria-label':'Étapes'}, FILTERS.filter(([key]) => ['todo', 'done', filter].includes(key) || data.counts[key]).map(([key, label]) =>
      el('a', {class:`chip${key === filter ? ' on' : ''}`, 'aria-current':key === filter ? 'page' : null, href:`/merchant/orders?status=${key}`}, label, data.counts[key] ? el('span', {}, String(data.counts[key])) : null))),
    data.items.length ? orderCards(data.items) : nothing,
    el('div', {class:'pagination'}, page > 0 ? el('a', {href:link(page - 1)}, 'Précédentes') : null, data.has_more ? el('a', {href:link(page + 1)}, 'Suivantes') : null));
}
