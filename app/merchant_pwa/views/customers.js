import {el, empty, initials, money, orderCards, orderDate} from '../components/ui.js';
// 0 : le client a bien commandé, mais tout a été annulé.
const summary = p => p.orders_count ? `${p.orders_count} commande${p.orders_count > 1 ? 's' : ''} · ${money(p.total, p.currency)}` : 'Commande annulée';
const chat = person => person.whatsapp_url ? el('a', {class:'chat', href:person.whatsapp_url, target:'_blank', rel:'noopener noreferrer', 'aria-label':`Écrire à ${person.name} sur WhatsApp`}, 'WhatsApp') : null;
const avatar = person => el('span', {class:'avatar', 'aria-hidden':'true'}, initials(person.name));

export function customersView(data) {
  const list = el('ul', {class:'catalog-list person-list'}); const none = el('p', {class:'muted', role:'status'});
  function draw(text) {
    const wanted = text.trim().toLowerCase(); const digits = wanted.replace(/\D/g, '');
    const found = data.items.filter(p => p.name.toLowerCase().includes(wanted) || (digits && p.phone.replace(/\D/g, '').includes(digits)));
    list.replaceChildren(...found.map(p => el('li', {}, el('a', {class:'person', href:p.href}, avatar(p),
      el('span', {class:'who'}, el('strong', {}, p.name), el('span', {class:'muted'}, summary(p)))), chat(p))));
    none.textContent = found.length ? '' : 'Aucun client ne correspond.';
  }
  const finder = el('input', {type:'search', class:'finder', placeholder:'Chercher un nom ou un numéro', 'aria-label':'Chercher un client', oninput:() => draw(finder.value)});
  if (data.items.length) draw('');
  return el('section', {}, el('h1', {}, 'Clients'),
    data.items.length ? [el('p', {class:'intro'}, 'Les personnes qui ont commandé dans votre boutique en ligne.'), data.items.length > 5 ? finder : null, list, none]
      : empty('Aucun client pour le moment', 'Chaque personne qui commande apparaîtra ici, avec son numéro et ses commandes.'));
}

export function customerView({customer, orders}) {
  return el('section', {}, el('a', {href:'/merchant/module/customers', class:'back'}, '← Tous les clients'),
    el('div', {class:'order-head'}, el('div', {}, el('h1', {}, customer.name), el('p', {}, customer.phone))),
    el('section', {class:'panel'}, el('dl', {class:'facts'},
      el('div', {}, el('dt', {}, 'Commandes'), el('dd', {}, customer.orders_count ? String(customer.orders_count) : 'Annulée')),
      el('div', {}, el('dt', {}, 'Total'), el('dd', {}, money(customer.total, customer.currency))),
      el('div', {}, el('dt', {}, 'Dernière'), el('dd', {}, orderDate(customer.last_order_at)))),
      el('div', {class:'contact-row'}, chat(customer), el('a', {class:'secondary', href:`tel:${customer.phone.replace(/[^+0-9]/g, '')}`}, 'Appeler'))),
    el('h2', {class:'stock-title'}, 'Ses commandes'), orderCards(orders));
}
