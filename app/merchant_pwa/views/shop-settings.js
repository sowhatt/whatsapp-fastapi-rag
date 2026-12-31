import {el} from '../components/ui.js';
import {api} from '../api.js';
import {state, hold} from '../store.js';
import {applyTheme} from '../theme.js';
import {shopCard} from '../components/shop-link.js';
import {photoPicker, removePhoto} from '../components/image.js';

const FIELDS = ['display_name', 'description', 'contact_whatsapp', 'address', 'city'];

export function shopSettingsView(initial) {
  let data = initial; let message = ''; let ok = false; let saving = false;
  const form = {}; FIELDS.forEach(k => { form[k] = data[k] || ''; }); form.primary_color = data.primary_color || '';
  const root = el('section', {});
  const preview = el('div', {class:'shop-preview', 'aria-hidden':'true'});
  function paint() {
    preview.style.background = form.primary_color || '#171717';
    preview.replaceChildren(el('strong', {}, form.display_name || 'Ma boutique'), el('span', {}, form.description || 'Votre description apparaîtra ici.'));
  }
  function field(key, label, {multiline = false, hint = '', type = 'text', max = 150, mode} = {}) {
    const input = el(multiline ? 'textarea' : 'input', {id:`f-${key}`, maxlength:String(max), ...(multiline ? {rows:'3'} : {type}), ...(mode ? {inputmode:mode} : {})});
    input.value = form[key];
    input.addEventListener('input', () => { form[key] = input.value; hold('form', true); paint(); });
    return el('div', {class:'field'}, el('label', {for:`f-${key}`}, label), input, hint ? el('p', {class:'muted'}, hint) : null);
  }
  async function save(event) {
    event.preventDefault(); if (saving) return;
    saving = true; message = ''; draw();
    try { data = await api('/store', {method:'PUT', body:JSON.stringify(form)}); ok = true; hold('form', false); if (state.bootstrap) { state.bootstrap.merchant.display_name = data.display_name; state.bootstrap.merchant.theme = data.theme; }
      applyTheme(data.theme); message = 'Vos réglages sont enregistrés. Votre boutique est à jour.'; }
    catch (error) { ok = false; message = error.message; }
    saving = false; draw();
  }
  function mediaBlock(kind, label, urlKey) {
    const url = data[urlKey];
    const set = value => { data = {...data, [urlKey]:value}; message = ''; draw(); };
    return el('div', {class:'field'}, el('span', {class:'label'}, label),
      url ? el('img', {class:kind === 'logo' ? 'thumb-lg' : 'banner-thumb', src:url, alt:''}) : null,
      el('div', {class:'photo-row'},
        photoPicker({kind, label:url ? 'Changer' : 'Ajouter', onDone:set, onError:m => { ok = false; message = m; draw(); }}),
        url ? el('button', {type:'button', class:'link-danger', onclick:async () => { try { await removePhoto(kind); set(null); } catch (e) { ok = false; message = e.message; draw(); } }}, 'Retirer') : null));
  }
  function draw() {
    const swatches = el('div', {class:'swatches', role:'radiogroup', 'aria-label':'Couleur de la boutique'}, data.palette.map(c => {
      const swatch = el('button', {type:'button', class:`swatch${form.primary_color === c.value ? ' on' : ''}`, role:'radio', 'aria-checked':String(form.primary_color === c.value),
        'aria-label':c.label, onclick:() => { form.primary_color = c.value; hold('form', true); draw(); }});
      swatch.style.background = c.value; // un attribut style serait bloqué par la politique de sécurité
      return swatch;
    }));
    root.replaceChildren(el('h1', {}, 'Ma boutique'),
      el('p', {class:'intro'}, 'Ce que vos clients voient en ouvrant votre lien. La couleur choisie s’applique aussi à cet espace.'), preview,
      el('form', {class:'panel shop-form', onsubmit:save},
        field('display_name', 'Nom de la boutique'),
        field('description', 'Description', {multiline:true, max:500, hint:'Une ou deux phrases pour présenter votre boutique.'}),
        el('div', {class:'field'}, el('span', {class:'label'}, 'Couleur'), swatches),
        data.media_enabled ? [mediaBlock('logo', 'Logo', 'logo_url'), mediaBlock('banner', 'Bannière', 'banner_url')] : null,
        field('contact_whatsapp', 'Numéro WhatsApp pour vos clients', {type:'tel', mode:'tel', max:20, hint:'Avec l’indicatif, par exemple +229 01 97 00 00 00. Laissez vide pour ne pas afficher de bouton WhatsApp.'}),
        field('address', 'Adresse', {max:300}), field('city', 'Ville', {max:120}),
        message ? el('p', {role:ok ? 'status' : 'alert', class:ok ? 'form-ok' : 'form-error'}, message) : null,
        el('button', {type:'submit', class:'primary', ...(saving ? {disabled:''} : {})}, saving ? 'Enregistrement…' : 'Enregistrer')),
      state.bootstrap ? shopCard(state.bootstrap.merchant) : '');
    paint();
  }
  draw();
  return root;
}
