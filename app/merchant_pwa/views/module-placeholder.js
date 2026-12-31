import {el, empty, icon} from '../components/ui.js';
import {api} from '../api.js';
import {hold} from '../store.js';
import {enablePush, dropPush} from '../push.js';
async function logout(feedback, button) {
  if (!window.confirm('Se déconnecter de cet appareil ? Il vous faudra un nouveau lien de connexion pour revenir.')) return;
  button.disabled = true;
  try {
    const response = await fetch('/merchant/deconnexion', {method:'POST', credentials:'same-origin', headers:{'X-Merchant-Request':'1'}});
    if (!response.ok) throw new Error();
    await dropPush();
    location.assign('/merchant');
  } catch { feedback.textContent = 'Déconnexion impossible. Vérifiez votre réseau puis réessayez.'; button.disabled = false; }
}
function whatsappAlert() {
  const box = el('div', {class:'whatsapp-alert'}, el('h2', {}, 'Commandes sur WhatsApp'), el('p', {role:'status'}, 'Chargement…'));
  function draw(data, message = '', failed = false) {
    const phone = el('input', {id:'alert-phone', type:'tel', inputmode:'tel', autocomplete:'tel', maxlength:'20', oninput:() => hold('form', true)});
    phone.value = data.phone;
    const send = async (button, active) => {
      button.disabled = true;
      try {
        const next = await api('/whatsapp-alert', {method:'PUT', body:JSON.stringify({active, phone:phone.value})});
        hold('form', false); draw(next, active ? 'C’est activé. Vous recevrez un message à chaque nouvelle commande.' : 'Les messages WhatsApp sont arrêtés.');
      } catch (error) { draw({...data, phone:phone.value}, error.message, true); }
    };
    box.replaceChildren(el('h2', {}, 'Commandes sur WhatsApp'),
      el('p', {}, data.active ? `Un message arrive au ${data.phone} à chaque nouvelle commande.` : 'Recevez aussi un message WhatsApp de Whatzabi à chaque nouvelle commande. Vous pouvez l’arrêter ici à tout moment.'),
      data.active ? el('button', {type:'button', class:'secondary', onclick:e => send(e.currentTarget, false)}, 'Arrêter les messages WhatsApp')
        : el('form', {class:'shop-form', onsubmit:e => { e.preventDefault(); send(e.currentTarget.querySelector('button'), true); }},
          el('div', {class:'field'}, el('label', {for:'alert-phone'}, 'Votre numéro WhatsApp'), phone),
          el('button', {type:'submit', class:'primary'}, 'Oui, m’écrire sur WhatsApp')),
      message ? el('p', {role:failed ? 'alert' : 'status', class:failed ? 'form-error' : 'form-ok'}, message) : '');
  }
  api('/whatsapp-alert').then(data => draw(data)).catch(error => draw({active:false, phone:''}, error.message, true));
  return box;
}
export function moduleView(module, bootstrap) {
  if (!module) return empty('Page introuvable', 'Ce module n’appartient pas à votre espace. Revenez à l’accueil.');
  if (!module.enabled) return el('section', {}, el('p', {class:'eyebrow'}, bootstrap.merchant.business_label), el('h1', {}, module.label), empty('Pas encore disponible', module.description));
  if (module.key === 'profile') return el('section', {class:'panel'}, el('h1', {}, 'Profil de la boutique'),
    el('h2', {}, bootstrap.merchant.display_name), el('p', {}, bootstrap.merchant.business_label), el('p', {}, `${bootstrap.merchant.country_code} · ${bootstrap.merchant.currency}`), el('p', {class:'muted'}, 'La gestion du profil et de la session sera reliée à la connexion commerçant sécurisée.'));
  if (module.key === 'settings') {
    const feedback = el('p', {role:'status'}); const leaving = el('p', {role:'alert', class:'form-error'});
    return el('section', {class:'panel'}, el('h1', {}, 'Paramètres'), el('h2', {}, 'Votre application, partout'),
      el('p', {}, 'Installez Whatzabi depuis le menu de votre navigateur. Sur iPhone : Partager, puis Sur l’écran d’accueil.'),
      el('h2', {}, 'Notifications sur cet appareil'),
      bootstrap.pwa.push_enabled ? el('button', {class:'primary', onclick:async event => {
        const button = event.currentTarget; button.disabled = true;
        try { await enablePush(); feedback.textContent = 'Les notifications sont activées sur cet appareil.'; }
        catch (error) { feedback.textContent = error.message; }
        finally { button.disabled = false; }
      }}, 'Activer les notifications') : el('p', {}, 'Les notifications ne sont pas encore disponibles.'), feedback,
      bootstrap.notifications.whatsapp_available ? whatsappAlert() : null,
      el('h2', {}, 'Session'), el('p', {}, 'Déconnectez-vous si vous prêtez ou changez ce téléphone. Les alertes s’arrêtent aussi sur cet appareil.'),
      el('button', {type:'button', class:'secondary', onclick:event => logout(leaving, event.currentTarget)}, 'Se déconnecter'), leaving);
  }
  // Un espace pas encore construit se présente, mais ne s'ouvre pas : pas de lien vers une page vide.
  const line = n => [icon(n.key), el('span', {}, el('strong', {}, n.label), el('small', {}, n.description)), el('span', {class:'end', 'aria-hidden':n.enabled ? 'true' : null}, n.enabled ? '→' : 'Pas encore disponible')];
  return el('section', {}, el('h1', {}, 'Plus'), el('ul', {class:'menu-list'}, bootstrap.navigation.filter(n => !n.mobile && n.key !== 'home' || !n.enabled).sort((a, b) => b.enabled - a.enabled)
    .map(n => el('li', {}, n.enabled ? el('a', {href:n.href}, line(n)) : el('div', {class:'soon'}, line(n))))));
}
