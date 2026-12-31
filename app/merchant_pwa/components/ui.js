import {api} from '../api.js';
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null) node.setAttribute(key, value);
  }
  node.append(...children.flat(Infinity).filter(x => x !== null && x !== undefined));
  return node;
}
const paths = {
  home: 'M3 10 12 3l9 7v10H3z M9 20v-7h6v7',
  orders: 'M6 3h12v18l-3-2-3 2-3-2-3 2z M9 8h6 M9 12h6',
  notifications: 'M5 17h14l-2-3V9a5 5 0 0 0-10 0v5z M10 21h4',
  stock: 'm3 7 9-4 9 4v10l-9 4-9-4z M3 7l9 4 9-4 M12 11v10',
  more: 'M5 5h3v3H5z M16 5h3v3h-3z M5 16h3v3H5z M16 16h3v3h-3z',
  calendar: 'M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4',
  profile: 'M4 9l1.5-5h13L20 9 M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0A2.7 2.7 0 0 0 20 9 M5 12v9h14v-9 M10 21v-5h4v5',
  customers: 'M5 8a4 4 0 1 0 8 0 4 4 0 0 0-8 0 M2 21a7 7 0 0 1 14 0 M16 4.500a4 4 0 0 1 0 7 M18 14.500a7 7 0 0 1 4 6.5',
  settings: 'M4 7h9 M17 7h3 M13 7a2 2 0 1 0 4 0 2 2 0 0 0-4 0 M4 17h3 M11 17h9 M7 17a2 2 0 1 0 4 0 2 2 0 0 0-4 0',
  catalog: 'M4 4h7v7H4z M14 4h6v7h-6z M4 14h7v6H4z M14 14h6v6h-6z',
  gallery: 'M4 5h16v14H4z M4 16l5-5 4 4 2-2 5 5 M15.500 8.500h.01',
  kitchen: 'M4 3v6c0 4 6 4 6 0V3 M7 3v18 M18 3v18 M18 3c-5 2-5 9 0 9',
};
export function icon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [k, v] of Object.entries({viewBox:'0 0 24 24', fill:'none', stroke:'currentColor', 'stroke-width':'1.7', 'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true'})) svg.setAttribute(k, v);
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', paths[key] || paths.catalog); svg.append(path); return svg;
}
export function empty(title, message) { return el('div', {class:'empty'}, icon('catalog'), el('h2', {}, title), el('p', {}, message)); }
export function errorState(error, retry) {
  const auth = error.status === 401;
  return el('section', {class:'empty error', role:'alert'}, icon('profile'),
    el('p', {class:'eyebrow'}, auth ? 'ESPACE SÉCURISÉ' : 'CONNEXION INTERROMPUE'),
    el('h1', {}, auth ? 'Votre boutique vous attend' : 'Impossible de charger cette page'),
    el('p', {}, auth ? 'Ouvrez le lien de connexion reçu par WhatsApp pour accéder à votre espace. Vos données restent protégées.' : error.message),
    el('button', {class:'primary', onclick:retry}, auth ? 'Vérifier la connexion' : 'Réessayer'));
}
// L'API renvoie des dates UTC sans fuseau (« 2026-11-28T22:28:51 ») : on les lit comme UTC.
export function orderDate(value) {
  if (!value) return '';
  const date = new Date(/(Z|[+-]\d\d:?\d\d)$/i.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('fr-FR', {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}).format(date);
}
// « FCFA » partout, comme sur la boutique (le navigateur écrirait « F CFA »).
export function money(value, currency) {
  if (['XOF', 'XAF'].includes(currency)) return `${new Intl.NumberFormat('fr-FR', {maximumFractionDigits:0}).format(value)}\u00a0FCFA`;
  return new Intl.NumberFormat('fr-FR', {style:'currency', currency}).format(value);
}
const articles = items => items.slice(0, 2).map(i => `${i.quantity} × ${i.name}`).join(', ') + (items.length > 2 ? ` et ${items.length - 2} autre${items.length > 3 ? 's' : ''}` : '');
export const CONFIRM = {cancelled:'Annuler cette commande ? Cette action est définitive.', completed:'Confirmer la remise au client ? Le stock sera mis à jour.'};
export const initials = name => String(name || '').trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase() || '·';
export const statusPill = order => el('span', {class:`pill ${order.status}`}, order.status_label);
// L'étape suivante se fait depuis la liste ; ouvrir la commande reste utile pour le détail ou un refus.
function nextStep(row) {
  if (!row.next_action) return null;
  const {status, label} = row.next_action; const feedback = el('p', {role:'alert', class:'form-error'});
  return el('div', {class:'order-next'}, el('button', {type:'button', class:'primary', 'aria-label':`${label}, ${row.customer_name || row.reference}`, onclick:async event => {
    if (CONFIRM[status] && !window.confirm(CONFIRM[status])) return;
    const button = event.currentTarget; button.disabled = true;
    try { await api(`/orders/${row.id}/status`, {method:'PATCH', body:JSON.stringify({status})}); window.dispatchEvent(new Event('merchant-refresh')); }
    catch (error) { feedback.textContent = error.message; button.disabled = false; }
  }}, label), feedback);
}
export function orderCards(rows) {
  if (!rows.length) return empty('Aucune commande pour le moment', 'Vos prochaines commandes apparaîtront ici.');
  return el('div', {class:'order-list'}, rows.map(row => el('article', {class:'order-card'}, el('a', {class:'order-main', href:row.href},
    el('div', {}, el('strong', {}, row.customer_name || row.reference), row.items.length ? el('p', {}, articles(row.items)) : null,
      el('p', {}, [row.delivery_label, row.payment_label, orderDate(row.created_at)].filter(Boolean).join(' · '))),
    el('div', {class:'order-total'}, statusPill(row), el('strong', {}, money(row.total, row.currency)))), nextStep(row))));
}
