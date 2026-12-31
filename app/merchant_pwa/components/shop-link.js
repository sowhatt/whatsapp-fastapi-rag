import {el} from './ui.js';
// Le lien public de la boutique : l'ouvrir, ou l'envoyer aux clients.
export function shopCard(merchant) {
  if (!merchant.is_public) return el('section', {class:'shop-card'}, el('div', {}, el('h2', {}, 'Votre boutique est hors ligne'),
    el('p', {}, 'Vos clients ne peuvent pas l’ouvrir pour le moment. Contactez Whatzabi pour la remettre en ligne.')));
  const url = merchant.public_url;
  const feedback = el('span', {class:'sr-only', role:'status'});
  const share = el('button', {type:'button', class:'btn light', onclick:async () => {
    if (navigator.share) { try { await navigator.share({title:merchant.display_name, text:`Découvrez ma boutique ${merchant.display_name}`, url}); } catch { /* partage annulé */ } return; }
    try { await navigator.clipboard.writeText(url); share.textContent = 'Lien copié'; feedback.textContent = 'Lien copié'; }
    catch { location.assign(`https://wa.me/?text=${encodeURIComponent(url)}`); }
  }}, 'Partager le lien');
  return el('section', {class:'shop-card', 'aria-label':'Votre boutique en ligne'},
    el('div', {}, el('h2', {}, 'Votre boutique est en ligne'), el('p', {}, url.replace(/^https?:\/\//, ''))),
    el('div', {class:'shop-card-actions'}, share,
      el('a', {class:'btn line', href:url, target:'_blank', rel:'noopener'}, 'Voir ma boutique')), feedback);
}
