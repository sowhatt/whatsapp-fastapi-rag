import {el, empty, initials, money} from '../components/ui.js';
import {api} from '../api.js';
import {photoPicker, removePhoto} from '../components/image.js';
import {hold} from '../store.js';
import {cutoutsView} from './cutouts.js';

const MODES = [['tracked', 'Je suis mon stock', 'Le nombre restant vient de Whatzabi Shop.'], ['daily', 'Quantité du jour', 'Un nombre à vendre, remis à neuf chaque jour.'], ['unlimited', 'Sur commande', 'Toujours disponible, vous préparez à la demande.']];
const FILTERS = [['tous', 'Tous', () => true], ['en-ligne', 'En ligne', i => i.is_published], ['hors-ligne', 'Hors ligne', i => !i.is_published], ['sans-photo', 'Sans photo', i => !i.image_url]];
export const thumb = item => item.image_url ? el('img', {class:'thumb', src:item.image_url, alt:'', loading:'lazy'}) : el('span', {class:'thumb blank', 'aria-hidden':'true'}, initials(item.name)[0]);
export const minutes = n => n < 60 ? `${n} min` : `${Math.floor(n / 60)} h${n % 60 ? ' ' + String(n % 60).padStart(2, '0') : ''}`;
export const stockText = item => {
  if (item.service_minutes) return `Prestation de ${minutes(item.service_minutes)}`;
  if (item.stock_mode === 'unlimited') return 'Sur commande';
  if (!item.stock_left) return item.stock_mode === 'daily' ? 'Épuisé pour aujourd’hui' : 'Épuisé';
  return item.stock_mode === 'daily' ? `Reste ${item.stock_left} aujourd’hui` : `Reste ${item.stock_left}`;
};
const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;

// `asked` : produit à ouvrir d'emblée (lien venu de l'écran Stock).
export function catalogView(initial, asked = null, start = null) {
  let filter = FILTERS.some(([key]) => key === start) ? start : 'tous'; let search = '';
  const list = el('div', {});
  const finder = el('input', {type:'search', class:'finder', placeholder:'Chercher un produit', 'aria-label':'Chercher un produit', oninput:() => { search = finder.value; drawList(); }});
  let data = initial; let openId = initial.items.some(i => i.product_id === asked) ? asked : null; let message = '';
  let trial = null; // essai de fond blanc en attente de réponse : {productId, cutout_id, before_url, after_url}
  let busy = false;
  const root = el('section', {});
  async function act(task) {
    try { data = await task(); message = ''; } catch (error) { message = error.message; }
    draw();
  }
  const save = (id, body) => act(async () => {
    const res = await api(`/catalog/${id}`, {method:'PUT', body:JSON.stringify(body)});
    return {...data, items:data.items.map(i => i.product_id === id ? res.item : i), published_count:res.published_count};
  });
  async function cutout(task) {
    if (busy) return;
    busy = true; message = ''; hold('cutout', true); draw();
    try { await task(); } catch (error) { message = error.message; }
    finally { busy = false; hold('cutout', false); draw(); }
  }
  const tryWhite = item => cutout(async () => {
    trial = {productId:item.product_id, ...await api('/photo-cutouts', {method:'POST', body:JSON.stringify({product_id:item.product_id})})};
  });
  const answer = keep => cutout(async () => {
    const {productId, cutout_id} = trial;
    const res = await api(`/photo-cutouts/${cutout_id}`, {method:'POST', body:JSON.stringify({keep})});
    trial = null;
    data = {...data, cutout:{...data.cutout, left:res.left},
      items:data.items.map(i => keep && i.product_id === productId ? {...i, image_url:res.image_url, white_background:true} : i)};
  });
  function whiteBackground(item) {
    const offer = data.cutout;
    if (!offer?.enabled || !item.image_url) return null;
    if (item.white_background) return el('p', {class:'form-ok'}, 'Fond blanc : fait.');
    const wait = busy ? '' : null;
    if (trial?.productId === item.product_id) return el('div', {class:'cutout'},
      el('div', {class:'cutout-pair'},
        el('figure', {}, el('img', {src:trial.before_url, alt:'Photo actuelle'}), el('figcaption', {}, 'Avant')),
        el('figure', {}, el('img', {src:trial.after_url, alt:'Photo sur fond blanc'}), el('figcaption', {}, 'Après'))),
      el('p', {class:'muted'}, 'Si vous gardez cette photo, elle remplace l’ancienne et compte pour 1 crédit.'),
      el('div', {class:'cutout-actions'},
        el('button', {type:'button', class:'primary', disabled:wait, onclick:() => answer(true)}, busy ? 'Un instant…' : 'Garder'),
        el('button', {type:'button', class:'secondary', disabled:wait, onclick:() => answer(false)}, 'Refuser')));
    if (!offer.left) return el('p', {class:'muted'}, `Fond blanc : vous n’avez plus de crédit. ${offer.pack_size} photos coûtent ${money(offer.pack_price, 'XOF')}, à demander à Whatzabi.`);
    return el('div', {class:'cutout'},
      el('button', {type:'button', class:'secondary', disabled:wait, onclick:() => tryWhite(item)}, busy ? 'Préparation…' : 'Mettre sur fond blanc'),
      el('p', {class:'muted'}, `Il vous reste ${plural(offer.left, 'photo')}. Vous verrez le résultat avant de choisir. Le traitement est fait par le service Photoroom.`));
  }
  function dailyEditor(item) {
    const set = value => { const n = Math.floor(Number(value)); hold('form', false); if (n >= 1) save(item.product_id, {stock_mode:'daily', daily_quantity:Math.min(9999, n)}); else drawList(); };
    const input = el('input', {id:'daily-quantity', type:'number', inputmode:'numeric', min:'1', max:'9999', value:String(item.daily_quantity ?? 10), oninput:() => hold('form', true), onchange:() => set(input.value)});
    // Les boutons partent du nombre affiché, y compris s'il vient d'être tapé.
    const step = (label, sign, delta) => el('button', {type:'button', class:'step', 'aria-label':label, onclick:() => set(Math.max(1, (Number(input.value) || 0) + delta))}, sign);
    return el('div', {class:'daily'}, el('label', {for:'daily-quantity'}, 'Quantité du jour'), step('Un de moins', '−', -1), input, step('Un de plus', '+', 1));
  }
  function row(item) {
    const open = openId === item.product_id;
    const toggle = el('button', {type:'button', class:`switch${item.is_published ? ' on' : ''}`, role:'switch',
      'aria-checked':String(item.is_published), 'aria-label':`Publier ${item.name} en ligne`,
      onclick:() => save(item.product_id, {published:!item.is_published})}, el('span', {class:'knob'}));
    const setPhoto = url => { data = {...data, items:data.items.map(i => i.product_id === item.product_id ? {...i, image_url:url, white_background:false} : i)}; trial = null; message = ''; draw(); };
    const photo = data.media_enabled ? el('div', {class:'photo-row'},
      item.image_url ? el('img', {class:'thumb-lg', src:item.image_url, alt:''}) : null,
      photoPicker({kind:'product', productId:item.product_id, label:item.image_url ? 'Changer la photo' : 'Ajouter une photo', onDone:setPhoto, onError:m => { message = m; draw(); }}),
      item.image_url ? el('button', {type:'button', class:'link-danger', onclick:async () => { try { await removePhoto('product', item.product_id); setPhoto(null); } catch (e) { message = e.message; draw(); } }}, 'Retirer') : null) : null;
    const detail = open ? el('div', {class:'catalog-detail'}, photo, data.media_enabled ? whiteBackground(item) : null,
      message ? el('p', {role:'alert', class:'form-error'}, message) : null,
      !item.is_published ? el('p', {class:'muted'}, item.service_minutes ? 'Mettez cette prestation en ligne pour que vos clients la voient.' : 'Mettez ce produit en ligne pour régler son stock.') : item.service_minutes ? el('p', {class:'muted'}, 'Vos clients demandent un rendez-vous ou un devis depuis sa page. Les demandes arrivent dans Whatzabi Shop, dans « Plus ».') : [
        el('p', {class:'eyebrow'}, 'Comment gérer le stock ?'),
        MODES.map(([mode, label, hint]) => el('button', {type:'button', class:`mode${item.stock_mode === mode ? ' active' : ''}`, 'aria-pressed':String(item.stock_mode === mode),
          onclick:() => save(item.product_id, mode === 'daily' ? {stock_mode:mode, daily_quantity:item.daily_quantity || 10} : {stock_mode:mode})}, label, el('small', {}, hint))),
        item.stock_mode === 'daily' ? dailyEditor(item) : null
      ]) : null;
    return el('li', {class:`catalog-row${item.product_id === asked ? ' asked' : ''}`}, el('div', {class:'catalog-main'},
      thumb(item),
      el('button', {type:'button', class:'catalog-name', 'aria-expanded':String(open), onclick:() => { openId = open ? null : item.product_id; message = ''; draw(); }},
        el('strong', {}, item.name), el('span', {class:'muted'}, `${money(item.price, item.currency)} · ${item.is_published ? stockText(item) : 'Hors ligne'}`)), toggle), detail);
  }
  function publishAll(ready, incomplete) {
    const skipped = incomplete ? ` ${plural(incomplete, 'produit')} sans prix ${incomplete > 1 ? 'resteront' : 'restera'} hors ligne.` : '';
    if (window.confirm(`Mettre ${plural(ready, 'produit')} en ligne ? Vos clients pourront les voir et les commander.${skipped}`))
      act(() => api('/catalog/publish-all', {method:'POST', body:'{}'}));
  }
  function openBatch() {
    trial = null; message = ''; openId = null;
    root.replaceChildren(cutoutsView(data, updated => { data = updated; draw(); window.scrollTo(0, 0); }));
    window.scrollTo(0, 0);
  }
  function batchCard() {
    const offer = data.cutout;
    if (!data.media_enabled || !offer?.enabled) return null;
    const todo = data.items.filter(i => i.image_url && !i.white_background).length;
    if (!offer.ready && !offer.waiting && todo < 2) return null;
    const label = offer.ready ? `Vérifier ${plural(offer.ready, 'photo')} sur fond blanc` : offer.waiting ? `Fond blanc : ${plural(offer.waiting, 'photo')} en cours` : 'Fond blanc sur plusieurs photos';
    return el('div', {class:'catalog-actions'}, el('button', {type:'button', class:offer.ready ? 'primary' : 'secondary', disabled:busy ? '' : null, onclick:openBatch}, label));
  }
  function drawList() {
    const wanted = search.trim().toLowerCase(); const keep = FILTERS.find(([key]) => key === filter)[2];
    const shown = data.items.filter(i => (keep(i) && (i.name || '').toLowerCase().includes(wanted)) || i.product_id === openId);
    list.replaceChildren(data.items.length > 5 ? el('div', {class:'chips', role:'group', 'aria-label':'Filtrer les produits'}, FILTERS.map(([key, label, test]) => el('button', {type:'button', class:`chip${key === filter ? ' on' : ''}`, 'aria-pressed':String(key === filter),
        onclick:() => { filter = key; openId = null; drawList(); }}, label, el('span', {}, String(data.items.filter(test).length))))) : '',
      shown.length ? el('ul', {class:'catalog-list'}, shown.map(row)) : el('p', {class:'muted', role:'status'}, 'Aucun produit ne correspond.'));
  }
  function draw() {
    drawList();
    const hidden = data.items.filter(i => !i.is_published); const ready = hidden.filter(i => i.price > 0 && (i.name || '').trim()).length;
    root.replaceChildren(...[el('h1', {}, 'Mes produits'),
      el('p', {class:'intro'}, data.total_count ? `${plural(data.published_count, 'produit')} en ligne sur ${data.total_count}.` : ''),
      ready ? el('div', {class:'catalog-actions'}, el('button', {type:'button', class:'primary', onclick:() => publishAll(ready, hidden.length - ready)}, `Mettre en ligne ${plural(ready, 'produit')}`)) : null,
      batchCard(),
      message && openId === null ? el('p', {role:'alert', class:'form-error'}, message) : null,
      data.items.length > 5 ? finder : null,
      data.items.length ? list : empty('Aucun produit', 'Ajoutez vos produits dans Whatzabi Shop, ils apparaîtront ici.')].filter(Boolean));
  }
  draw();
  return root;
}
