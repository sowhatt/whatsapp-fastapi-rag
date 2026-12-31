import {el, empty} from '../components/ui.js';
import {stockText} from './catalog.js';

// Lecture seule : ce qui reste à vendre en ligne, le plus urgent d'abord. Le réglage se fait dans « Mes produits ».
export function stockView(data) {
  const online = data.items.filter(i => i.is_published);
  const out = i => i.stock_mode !== 'unlimited' && !i.stock_left;
  const low = i => i.stock_mode !== 'unlimited' && i.stock_left > 0 && i.stock_left <= data.low_stock_threshold;
  const groups = [
    ['Épuisés', online.filter(out)],
    ['Bientôt épuisés', online.filter(low)],
    ['Disponibles', online.filter(i => !out(i) && !low(i))],
  ];
  const row = item => el('li', {class:'catalog-row'}, el('a', {class:'catalog-main stock-link', href:`/merchant/catalog?product=${item.product_id}`},
    item.image_url ? el('img', {class:'thumb', src:item.image_url, alt:'', loading:'lazy'}) : null,
    el('span', {class:'catalog-name'}, el('strong', {}, item.name), el('span', {class:'muted'}, stockText(item))),
    el('span', {'aria-hidden':'true'}, '→')));
  return el('section', {}, el('p', {class:'eyebrow'}, 'VOTRE BOUTIQUE EN LIGNE'), el('h1', {}, 'Stock'),
    el('p', {class:'intro'}, 'Ce qui reste à vendre en ligne. Touchez un produit pour changer sa façon de gérer le stock. Les entrées de marchandise se font dans Whatzabi Shop.'),
    online.length ? groups.filter(([, items]) => items.length).map(([title, items]) => [
      el('h2', {class:'stock-title'}, `${title} (${items.length})`), el('ul', {class:'catalog-list'}, items.map(row))])
      : empty('Aucun produit en ligne', 'Mettez vos produits en ligne dans « Produits » pour suivre leur stock ici.'));
}
