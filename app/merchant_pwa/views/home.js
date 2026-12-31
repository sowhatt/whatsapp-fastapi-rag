import {el, empty, orderCards} from '../components/ui.js';
import {shopCard} from '../components/shop-link.js';
export function home(bootstrap, data) {
  const merchant = bootstrap.merchant;
  const left = data.setup.filter(s => !s.done).length;
  const steps = data.stats.filter(s => s.status !== 'payment');
  return el('div', {},
    el('p', {class:'eyebrow'}, new Intl.DateTimeFormat('fr-FR', {dateStyle:'full'}).format(new Date())),
    el('h1', {}, 'Bonjour'),
    bootstrap.configuration_required ? empty('Configuration à compléter', 'Votre type d’activité doit être configuré pour activer vos modules.') : shopCard(merchant),
    steps.length ? el('section', {class:'stats', 'aria-label':'Vos commandes en cours'}, steps.map(s =>
      el('a', {class:`stat${s.value ? ' on' : ''}`, href:`/merchant/orders?status=${s.status}`}, el('span', {}, s.label), el('strong', {}, String(s.value))))) : null,
    data.urgent.length ? el('section', {class:'panel'}, el('h2', {}, 'À votre attention'),
      data.urgent.map(a => el('a', {href:a.href, class:'attention'}, el('span', {}, a.label), el('strong', {}, String(a.value))))) : null,
    left ? el('section', {class:'panel'}, el('h2', {}, `Terminez votre boutique : encore ${left} étape${left > 1 ? 's' : ''}`),
      el('ul', {class:'setup'}, data.setup.map(s => el('li', {}, s.done
        ? el('span', {class:'step-done'}, el('span', {class:'mark', 'aria-hidden':'true'}, '✓'), s.label, el('span', {class:'sr-only'}, ' : fait'))
        : el('a', {href:s.href}, el('span', {class:'mark', 'aria-hidden':'true'}), s.label, el('span', {class:'go', 'aria-hidden':'true'}, '→')))))) : null,
    steps.length ? el('section', {}, el('h2', {class:'stock-title'}, 'Dernières commandes'),
      data.recent_orders.length ? orderCards(data.recent_orders) : empty('Aucune commande pour le moment', 'Partagez le lien de votre boutique : vos commandes arriveront ici.')) : null,
    ['restaurant','rental'].includes(merchant.business_type) ? el('section', {class:'future'}, el('h2', {}, merchant.business_type === 'restaurant' ? 'Votre futur espace cuisine' : 'Votre futur calendrier de location'), el('p', {}, 'Pas encore disponible. Retrouvez sa présentation dans « Plus ».')) : null);
}
