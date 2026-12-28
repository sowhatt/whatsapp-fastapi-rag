import {el, empty, money} from '../components/ui.js';
import {api} from '../api.js';
import {photoPicker, removePhoto} from '../components/image.js';

const MODES = [['tracked', 'Je suis mon stock'], ['daily', 'Quantité du jour'], ['unlimited', 'Sur commande']];
const stockText = item => {
  if (item.stock_mode === 'unlimited') return 'Sur commande';
  if (!item.stock_left) return item.stock_mode === 'daily' ? 'Épuisé pour aujourd’hui' : 'Épuisé';
  return item.stock_mode === 'daily' ? `Reste ${item.stock_left} aujourd’hui` : `Reste ${item.stock_left}`;
};
const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;

export function catalogView(initial) {
  let data = initial; let openId = null; let message = '';
  const root = el('section', {});
  async function act(task) {
    try { data = await task(); message = ''; } catch (error) { message = error.message; }
    draw();
  }
  const save = (id, body) => act(async () => {
    const res = await api(`/catalog/${id}`, {method:'PUT', body:JSON.stringify(body)});
    return {...data, items:data.items.map(i => i.product_id === id ? res.item : i), published_count:res.published_count};
  });
  function row(item) {
    const open = openId === item.product_id;
    const toggle = el('button', {type:'button', class:`switch${item.is_published ? ' on' : ''}`, role:'switch',
      'aria-checked':String(item.is_published), 'aria-label':`Publier ${item.name} en ligne`,
      onclick:() => save(item.product_id, {published:!item.is_published})}, el('span', {class:'knob'}));
    const setPhoto = url => { data = {...data, items:data.items.map(i => i.product_id === item.product_id ? {...i, image_url:url} : i)}; message = ''; draw(); };
    const photo = data.media_enabled ? el('div', {class:'photo-row'},
      item.image_url ? el('img', {class:'thumb-lg', src:item.image_url, alt:''}) : null,
      photoPicker({kind:'product', productId:item.product_id, label:item.image_url ? 'Changer la photo' : 'Ajouter une photo', onDone:setPhoto, onError:m => { message = m; draw(); }}),
      item.image_url ? el('button', {type:'button', class:'link-danger', onclick:async () => { try { await removePhoto('product', item.product_id); setPhoto(null); } catch (e) { message = e.message; draw(); } }}, 'Retirer') : null) : null;
    const detail = open ? el('div', {class:'catalog-detail'}, photo,
      !item.is_published ? el('p', {class:'muted'}, 'Mettez ce produit en ligne pour régler son stock.') : [
        el('p', {class:'eyebrow'}, 'Comment gérer le stock ?'),
        MODES.map(([mode, label]) => el('button', {type:'button', class:`mode${item.stock_mode === mode ? ' active' : ''}`, 'aria-pressed':String(item.stock_mode === mode),
          onclick:() => save(item.product_id, mode === 'daily' ? {stock_mode:mode, daily_quantity:item.daily_quantity || 10} : {stock_mode:mode})}, label)),
        item.stock_mode === 'daily' ? el('div', {class:'daily'}, el('span', {}, 'Quantité du jour'),
          el('button', {type:'button', class:'step', 'aria-label':'Moins', onclick:() => save(item.product_id, {stock_mode:'daily', daily_quantity:Math.max(1, (item.daily_quantity || 10) - 5)})}, '−'),
          el('strong', {}, String(item.daily_quantity ?? 10)),
          el('button', {type:'button', class:'step', 'aria-label':'Plus', onclick:() => save(item.product_id, {stock_mode:'daily', daily_quantity:(item.daily_quantity || 10) + 5})}, '+')) : null
      ]) : null;
    return el('li', {class:'catalog-row'}, el('div', {class:'catalog-main'},
      item.image_url ? el('img', {class:'thumb', src:item.image_url, alt:'', loading:'lazy'}) : null,
      el('button', {type:'button', class:'catalog-name', 'aria-expanded':String(open), onclick:() => { openId = open ? null : item.product_id; draw(); }},
        el('strong', {}, item.name), el('span', {class:'muted'}, `${money(item.price, item.currency)} · ${stockText(item)}`)), toggle), detail);
  }
  function publishAll(ready, incomplete) {
    const skipped = incomplete ? ` ${plural(incomplete, 'produit')} sans prix ${incomplete > 1 ? 'resteront' : 'restera'} hors ligne.` : '';
    if (window.confirm(`Mettre ${plural(ready, 'produit')} en ligne ? Vos clients pourront les voir et les commander.${skipped}`))
      act(() => api('/catalog/publish-all', {method:'POST', body:'{}'}));
  }
  function draw() {
    const hidden = data.items.filter(i => !i.is_published); const ready = hidden.filter(i => i.price > 0 && (i.name || '').trim()).length;
    root.replaceChildren(...[el('p', {class:'eyebrow'}, 'VOTRE BOUTIQUE EN LIGNE'), el('h1', {}, 'Mes produits'),
      el('p', {class:'intro'}, data.total_count ? `${plural(data.published_count, 'produit')} en ligne sur ${data.total_count}.` : ''),
      ready ? el('div', {class:'catalog-actions'}, el('button', {type:'button', class:'primary', onclick:() => publishAll(ready, hidden.length - ready)}, 'Tout publier')) : null,
      message ? el('p', {role:'alert', class:'form-error'}, message) : null,
      data.items.length ? el('ul', {class:'catalog-list'}, data.items.map(row)) : empty('Aucun produit', 'Ajoutez vos produits dans Whatzabi Shop, ils apparaîtront ici.')].filter(Boolean));
  }
  draw();
  return root;
}
