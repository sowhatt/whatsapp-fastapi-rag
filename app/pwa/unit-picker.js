// whatzabi-unit-picker-v1
// Unité de vente : une liste déroulante (unités courantes + unités déjà
// utilisées dans le catalogue) avec « Autre unité… » pour saisir une unité
// spécifique. Le champ texte d'origine reste la source de vérité, donc tout
// le code existant qui lit ou écrit sa valeur continue de fonctionner.
(() => {
  const COMMON = ['unité', 'pièce', 'paire', 'carton', 'sac', 'paquet', 'boîte', 'bouteille', 'bidon',
    'sachet', 'kg', 'g', 'litre', 'mètre', 'yard', 'casier', 'bassine', 'tas', 'douzaine', 'rouleau', 'complet', 'pagne'];
  const OTHER = '__autre__';
  const key = (u) => String(u || '').trim().toLowerCase();

  function catalogUnits() {
    try {
      // `state` est l'état global de app.js (portée globale des scripts classiques).
      return (typeof state !== 'undefined' && state?.products ? state.products : []).map((p) => p.unit).filter(Boolean);
    } catch { return []; }
  }

  function enhance(input) {
    if (!input || input.dataset.unitPicker) return;
    input.dataset.unitPicker = '1';
    const select = document.createElement('select');
    select.className = 'unit-picker';
    select.setAttribute('aria-label', 'Unité de vente');
    input.before(select);
    input.placeholder = 'Écris l’unité (ex. demi-sac, botte, seau)';

    const proto = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');

    function fill() {
      const seen = new Set();
      const units = [];
      for (const u of [...COMMON, ...catalogUnits(), proto.get.call(input)]) {
        const k = key(u);
        if (!k || seen.has(k)) continue;
        seen.add(k); units.push(String(u).trim());
      }
      select.innerHTML = units.map((u) => `<option value="${u.replace(/"/g, '&quot;')}">${u.replace(/</g, '&lt;')}</option>`).join('')
        + `<option value="${OTHER}">Autre unité…</option>`;
    }

    function sync() {
      const current = proto.get.call(input).trim();
      if (!select.options.length || ![...select.options].some((o) => key(o.value) === key(current))) fill();
      const match = [...select.options].find((o) => key(o.value) === key(current));
      if (current && match) {
        select.value = match.value;
        input.hidden = true;
      } else if (current) {
        select.value = OTHER;
        input.hidden = false;
      } else {
        select.value = 'unité';
        proto.set.call(input, 'unité');
        input.hidden = true;
      }
    }

    // Toute écriture de la valeur par le code existant (édition d'un produit,
    // remise à zéro du formulaire, scan) resynchronise la liste.
    Object.defineProperty(input, 'value', {
      configurable: true,
      get() { return proto.get.call(this); },
      set(v) { proto.set.call(this, v); sync(); },
    });

    select.addEventListener('focus', () => { const v = select.value; fill(); select.value = [...select.options].some((o) => o.value === v) ? v : OTHER; });
    select.addEventListener('change', () => {
      if (select.value === OTHER) {
        input.hidden = false;
        proto.set.call(input, '');
        input.focus();
      } else {
        input.hidden = true;
        proto.set.call(input, select.value);
      }
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    fill();
    sync();
  }

  function init() {
    enhance(document.getElementById('productUnit'));
    enhance(document.getElementById('purchaseNewProductUnit'));
    const preset = document.getElementById('productUnitPreset');
    if (preset) preset.hidden = true; // remplacé par la liste unique
    const help = document.getElementById('productUnitHelp');
    if (help) help.textContent = 'Choisissez l’unité dans la liste, ou « Autre unité… » pour en écrire une.';
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  window.whatzabiUnitPicker = { enhance };
})();
