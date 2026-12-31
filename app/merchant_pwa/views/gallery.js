import {el, empty} from '../components/ui.js';
import {api} from '../api.js';
import {hold} from '../store.js';
import {compressImage} from '../components/image.js';

const EXAMPLES = {hairdressing:'Ex. Nattes collées', tailoring:'Ex. Robe en pagne', plumbing:'Ex. Salle de bain refaite'};

// Les modèles que le commerçant montre sur sa page : une photo, le lien d'une vidéo, ou les deux.
export function galleryView(initial) {
  let data = initial; let editing = null; let form = null; let message = ''; let failed = false; let busy = false;
  const root = el('section', {});
  const word = data.word; const feminine = word === 'réalisation';
  const one = `${feminine ? 'une' : 'un'} ${word}`; const this_ = `${feminine ? 'cette' : 'ce'} ${word}`;
  const service = id => data.services.find(s => s.id === id)?.name;

  function start(item) {
    editing = item || 'new'; message = '';
    form = {title:item?.title || '', video_url:item?.video_url || '', product_id:item?.product_id || null, image:item?.image_url || null, photo:null, remove_photo:false};
    draw(); root.querySelector('h1').scrollIntoView({block:'start'});
  }
  function stop() { editing = null; form = null; hold('form', false); draw(); window.scrollTo(0, 0); }
  async function run(task, done) {
    if (busy) return;
    busy = true; message = ''; draw();
    try { data = await task(); busy = false; failed = false; message = done; stop(); }
    catch (error) { busy = false; failed = true; message = error.message; draw(); root.querySelector('.form-error')?.scrollIntoView({block:'center'}); }
  }
  function submit(event) {
    event.preventDefault();
    if (!form.title.trim()) { failed = true; message = 'Donnez un nom court, vos clients le verront.'; draw(); return; }
    if (!form.image && !form.video_url.trim()) { failed = true; message = data.media_enabled ? 'Ajoutez une photo ou le lien d’une vidéo.' : 'Ajoutez le lien d’une vidéo.'; draw(); return; }
    const {title, product_id, photo, remove_photo} = form;
    const body = JSON.stringify({title, product_id, photo, remove_photo, video_url:form.video_url.trim() || null});
    const id = editing.id;
    run(() => api(id ? `/gallery/${id}` : '/gallery', {method:id ? 'PUT' : 'POST', body}), id ? 'C’est modifié sur votre page.' : 'C’est visible sur votre page.');
  }
  function photoField() {
    const input = el('input', {type:'file', accept:'image/*', class:'file-input', hidden:''});
    input.addEventListener('cancel', () => hold('photo', false));
    input.addEventListener('change', async () => {
      const file = input.files?.[0]; input.value = '';
      if (!file) { hold('photo', false); return; }
      try { form.photo = await compressImage(file, 1200, 0.78); form.image = `data:image/jpeg;base64,${form.photo}`; form.remove_photo = false; message = ''; hold('form', true); }
      catch (error) { failed = true; message = error.message; }
      hold('photo', false); draw();
    });
    // Aperçu : la politique de sécurité n'admet que les images du site, on dessine donc la photo choisie.
    let preview = null;
    if (form.photo) {
      preview = el('canvas', {class:'model-preview', role:'img', 'aria-label':'Photo choisie'});
      const bytes = Uint8Array.from(atob(form.photo), c => c.charCodeAt(0));
      createImageBitmap(new Blob([bytes], {type:'image/jpeg'})).then(bitmap => {
        preview.width = bitmap.width; preview.height = bitmap.height; preview.getContext('2d').drawImage(bitmap, 0, 0);
      }).catch(() => {});
    } else if (form.image) preview = el('img', {class:'model-preview', src:form.image, alt:'Photo actuelle'});
    return el('div', {class:'field'}, el('span', {class:'label'}, 'Photo'), preview,
      el('div', {class:'photo-row'},
        el('button', {type:'button', class:'secondary', onclick:() => { hold('photo', true); input.click(); }}, form.image ? 'Changer la photo' : 'Choisir une photo'), input,
        form.image ? el('button', {type:'button', class:'link-danger', onclick:() => { form.image = null; form.photo = null; form.remove_photo = true; hold('form', true); draw(); }}, 'Retirer') : null));
  }
  function bind(input, key, read = v => v) {
    input.addEventListener('input', () => { form[key] = read(input.value); hold('form', true); });
    return input;
  }
  function editor() {
    const title = bind(el('input', {id:'model-title', type:'text', maxlength:'80', autocomplete:'off', placeholder:EXAMPLES[data.trade] || 'Ex. Avant et après'}), 'title');
    const video = bind(el('input', {id:'model-video', type:'url', inputmode:'url', maxlength:'1000', autocomplete:'off', placeholder:'https://www.tiktok.com/…'}), 'video_url');
    title.value = form.title; video.value = form.video_url;
    const linked = bind(el('select', {id:'model-service'}, el('option', {value:''}, 'Aucun, le client choisira'), data.services.map(s => el('option', {value:String(s.id)}, s.name))), 'product_id', v => Number(v) || null);
    linked.value = String(service(form.product_id) ? form.product_id : '');
    return el('form', {class:'panel shop-form', novalidate:'', onsubmit:submit},
      el('div', {class:'field'}, el('label', {for:'model-title'}, 'Nom'), title),
      data.media_enabled ? photoField() : null,
      el('div', {class:'field'}, el('label', {for:'model-video'}, 'Lien d’une vidéo (facultatif)'), video,
        el('p', {class:'muted'}, 'TikTok, Instagram, YouTube ou Facebook. Dans l’application, appuyez sur « Partager » puis « Copier le lien ». La vidéo doit être publique.')),
      data.services.length ? el('div', {class:'field'}, el('label', {for:'model-service'}, 'Service à réserver'), linked,
        el('p', {class:'muted'}, `Vos clients réservent ce service quand ils choisissent ${this_}.`)) : null,
      el('p', {class:'model-rights'}, el('strong', {}, 'Montrez seulement votre propre travail. '), 'Si on reconnaît la personne sur la photo ou la vidéo, demandez-lui d’abord son accord.'),
      message ? el('p', {role:'alert', class:'form-error'}, message) : null,
      el('div', {class:'cutout-actions'}, el('button', {type:'submit', class:'primary', disabled:busy ? '' : null}, busy ? 'Envoi…' : editing.id ? 'Enregistrer' : 'Montrer sur ma page'),
        el('button', {type:'button', class:'secondary', disabled:busy ? '' : null, onclick:() => { message = ''; stop(); }}, 'Annuler')));
  }
  function card(item, index) {
    const wait = busy ? '' : null;
    return el('li', {}, el('div', {class:'model-shot'}, item.image_url ? el('img', {src:item.image_url, alt:'', loading:'lazy'}) : el('span', {}, `Vidéo ${item.platform}`),
        item.image_url && item.video_url ? el('span', {class:'model-tag'}, 'Vidéo') : null),
      el('strong', {}, item.title), el('span', {class:'muted'}, service(item.product_id) || 'Sans service relié'),
      el('div', {class:'model-actions'},
        el('button', {type:'button', class:'secondary', disabled:wait, 'aria-label':`Modifier ${item.title}`, onclick:() => start(item)}, 'Modifier'),
        index ? el('button', {type:'button', class:'secondary', disabled:wait, 'aria-label':`Mettre ${item.title} en premier`, onclick:() => run(() => api(`/gallery/${item.id}/first`, {method:'POST', body:'{}'}), `« ${item.title} » est en premier.`)}, 'En premier') : null,
        el('button', {type:'button', class:'link-danger', disabled:wait, 'aria-label':`Retirer ${item.title}`, onclick:() => {
          if (window.confirm(`Retirer « ${item.title} » de votre page ?`)) run(() => api(`/gallery/${item.id}`, {method:'DELETE', body:'{}'}), `« ${item.title} » est retiré${feminine ? 'e' : ''} de votre page.`);
        }}, 'Retirer')));
  }
  function draw() {
    if (editing) { root.replaceChildren(el('h1', {}, editing.id ? 'Modifier' : `Ajouter ${one}`), editor()); return; }
    const full = data.items.length >= data.max;
    root.replaceChildren(...[el('h1', {}, `Mes ${data.plural}`),
      el('p', {class:'intro'}, `Vos clients voient ces photos et vidéos sur votre page, et réservent à partir de ${feminine ? 'celle' : 'celui'} qui leur plaît.`),
      message ? el('p', {role:failed ? 'alert' : 'status', class:failed ? 'form-error' : 'form-ok'}, message) : null,
      full ? el('p', {class:'muted'}, `Vous en montrez ${data.max}, le maximum. Retirez-en ${feminine ? 'une' : 'un'} pour en ajouter ${feminine ? 'une autre' : 'un autre'}.`)
        : el('div', {class:'catalog-actions'}, el('button', {type:'button', class:'primary', disabled:busy ? '' : null, onclick:() => start(null)}, `Ajouter ${one}`)),
      data.items.length ? el('ul', {class:'model-grid'}, data.items.map(card))
        : empty(`${feminine ? 'Aucune' : 'Aucun'} ${word} pour le moment`, 'Commencez par trois ou quatre photos nettes de votre travail.')].filter(Boolean));
  }
  draw();
  return root;
}
