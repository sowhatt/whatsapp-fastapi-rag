import {el, empty, money} from '../components/ui.js';
import {api} from '../api.js';

const CHUNK = 20; // le serveur limite chaque réponse à 20 choix
const plural = (n, word) => `${n} ${word}${n > 1 ? 's' : ''}`;

// Fond blanc sur plusieurs produits : choisir, lancer, puis garder ou refuser. onClose(catalogue) revient à la liste.
export function cutoutsView(catalog, onClose) {
  let data = catalog; let open = {left:catalog.cutout.left, items:[]}; let loaded = false;
  let picked = new Set(); let busy = ''; let message = ''; let timer = null;
  const root = el('section', {});
  const names = new Map(catalog.items.map(i => [i.product_id, i.name]));
  const waiting = () => open.items.filter(i => i.state === 'waiting');
  const ready = () => open.items.filter(i => i.state === 'ready');
  const room = () => Math.max(0, Math.min(100, open.left - waiting().length - ready().length));
  const choices = () => {
    const taken = new Set(open.items.filter(i => i.state === 'waiting' || i.state === 'ready').map(i => i.product_id));
    return data.items.filter(i => i.image_url && !i.white_background && !taken.has(i.product_id));
  };
  async function refresh() {
    clearTimeout(timer);
    try { open = await api('/photo-cutouts'); loaded = true; if (message.startsWith('Connexion')) message = ''; } catch (error) { message = error.message; }
    if (loaded && !root.isConnected && root.childElementCount) return; // écran quitté
    draw();
    if (waiting().length || !loaded) timer = setTimeout(() => root.isConnected && refresh(), 3000);
  }
  async function run(label, task) {
    if (busy) return;
    busy = label; message = ''; draw();
    try { await task(); } catch (error) { message = error.message; }
    busy = ''; await refresh();
  }
  const launch = () => run('Lancement…', async () => {
    await api('/photo-cutouts/batch', {method:'POST', body:JSON.stringify({product_ids:[...picked]})});
    picked = new Set();
  });
  const answer = (rows, keep) => run('Enregistrement…', async () => {
    let errors = 0;
    for (let i = 0; i < rows.length; i += CHUNK) {
      const res = await api('/photo-cutouts/decisions', {method:'POST', body:JSON.stringify({cutout_ids:rows.slice(i, i + CHUNK).map(r => r.cutout_id), keep})});
      errors += res.errors;
      data = {...data, items:data.items.map(p => res.images[p.product_id] ? {...p, image_url:res.images[p.product_id], white_background:true} : p)};
    }
    if (errors) message = `${plural(errors, 'photo')} n’${errors > 1 ? 'ont' : 'a'} pas pu être enregistrée${errors > 1 ? 's' : ''} : la photo du produit a peut-être changé.`;
  });
  function results(rows, disabled) {
    return [el('h2', {}, `${plural(rows.length, 'photo')} à vérifier`),
      el('p', {class:'muted'}, 'Chaque photo gardée remplace l’ancienne et compte pour 1 crédit. Une photo refusée ne compte pas.'),
      el('ul', {class:'cutout-grid'}, rows.map(r => el('li', {},
        el('div', {class:'cutout-result'}, el('img', {src:r.after_url, alt:`${names.get(r.product_id) || 'Produit'} sur fond blanc`, loading:'lazy'}),
          el('img', {class:'cutout-before', src:r.before_url, alt:'Photo actuelle', loading:'lazy'})),
        el('strong', {}, names.get(r.product_id) || 'Produit'),
        el('div', {class:'cutout-actions'},
          el('button', {type:'button', class:'primary', disabled, onclick:() => answer([r], true)}, 'Garder'),
          el('button', {type:'button', class:'secondary', disabled, onclick:() => answer([r], false)}, 'Refuser'))))),
      rows.length > 1 ? el('div', {class:'cutout-bar'}, el('button', {type:'button', class:'primary', disabled,
        onclick:() => { if (window.confirm(`Garder les ${rows.length} photos ? Elles remplacent les anciennes et comptent pour ${rows.length} crédits.`)) answer(rows, true); }}, busy || `Tout garder (${rows.length})`)) : null];
  }
  function chooser(rows, disabled) {
    const max = room();
    if (!max) return [el('p', {class:'muted'}, ready().length ? 'Vérifiez les photos prêtes avant d’en lancer d’autres.'
      : waiting().length ? '' : `Vous n’avez plus de crédit. ${data.cutout.pack_size} photos coûtent ${money(data.cutout.pack_price, 'XOF')}, à demander à Whatzabi.`)];
    const all = rows.slice(0, max); const full = picked.size >= max;
    return [el('h2', {}, 'Choisir des photos'),
      el('p', {class:'muted'}, rows.length > max ? `Vous pouvez en lancer ${max} pour le moment.` : 'Le meilleur résultat : un seul produit, en entier, bien au centre.'),
      el('div', {class:'cutout-actions'}, el('button', {type:'button', class:'secondary', disabled, onclick:() => { picked = picked.size ? new Set() : new Set(all.map(i => i.product_id)); draw(); }},
        picked.size ? 'Tout décocher' : `Tout choisir (${all.length})`)),
      el('ul', {class:'cutout-choices'}, rows.map(i => el('li', {}, el('label', {},
        el('input', {type:'checkbox', checked:picked.has(i.product_id) ? '' : null, disabled:disabled ?? (full && !picked.has(i.product_id) ? '' : null),
          onchange:event => { if (event.target.checked) picked.add(i.product_id); else picked.delete(i.product_id); draw(); }}),
        el('img', {class:'thumb', src:i.image_url, alt:'', loading:'lazy'}), el('span', {}, i.name))))),
      picked.size ? el('div', {class:'cutout-bar'}, el('p', {}, `${plural(picked.size, 'photo')} choisie${picked.size > 1 ? 's' : ''} : ${plural(picked.size, 'crédit')} au plus.`),
        el('button', {type:'button', class:'primary', disabled, onclick:launch}, busy || 'Mettre sur fond blanc')) : null];
  }
  function draw() {
    const disabled = busy ? '' : null; const todo = waiting(); const done = ready(); const rows = choices();
    const failed = open.items.filter(i => i.state === 'failed').length; const none = open.items.filter(i => i.state === 'empty');
    const noPhoto = data.items.filter(i => !i.image_url).length;
    root.replaceChildren(...[
      el('button', {type:'button', class:'link-back', onclick:() => { clearTimeout(timer); onClose({...data, cutout:{...data.cutout, left:open.left, waiting:todo.length, ready:done.length}}); }}, '← Mes produits'),
      el('h1', {}, 'Fond blanc'),
      el('p', {class:'intro'}, `Il vous reste ${plural(open.left, 'crédit')}. Le traitement est fait par le service Photoroom.`),
      message ? el('p', {role:'alert', class:'form-error'}, message) : null,
      !loaded ? el('p', {role:'status'}, 'Chargement…') : null,
      todo.length ? el('p', {role:'status', class:'cutout-status'}, `${plural(todo.length, 'photo')} en cours. Vous pouvez quitter cet écran : le travail continue.`) : null,
      none.length ? el('p', {class:'form-error'}, `Aucun produit trouvé sur : ${none.map(i => names.get(i.product_id) || 'Produit').join(', ')}. Reprenez la photo avec le produit seul et en entier.`) : null,
      failed ? el('p', {class:'form-error'}, `${plural(failed, 'photo')} n’${failed > 1 ? 'ont' : 'a'} pas pu être traitée${failed > 1 ? 's' : ''}. Aucun crédit n’a été compté : vous pouvez relancer.`) : null,
      done.length ? results(done, disabled) : null,
      loaded && rows.length ? chooser(rows, disabled) : null,
      loaded && !rows.length && !open.items.length ? empty('Aucune photo à traiter', noPhoto ? 'Ajoutez d’abord une photo à vos produits.' : 'Toutes vos photos ont déjà un fond blanc.') : null,
      loaded && noPhoto && rows.length ? el('p', {class:'muted'}, `${plural(noPhoto, 'produit')} sans photo : ajoutez-la d’abord depuis « Mes produits ».`) : null,
    ].flat(Infinity).filter(Boolean));
  }
  draw(); setTimeout(refresh);
  return root;
}
