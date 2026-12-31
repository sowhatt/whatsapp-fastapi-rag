// Couture : dicter les mesures. Le micro du navigateur écrit la phrase, on y lit les chiffres.
// Gratuit : rien n'est envoyé à notre serveur. Sans micro utilisable (souvent le cas dans une
// application ajoutée à l'écran d'accueil d'un iPhone), la dictée du clavier fait le même travail.
(() => {
  const WORDS = {
    chest: ['poitrine', 'poitrines', 'buste'], waist: ['taille', 'tailles', 'ceinture'], hips: ['hanche', 'hanches', 'bassin'],
    shoulders: ['epaule', 'epaules', 'carrure'], sleeve: ['manche', 'manches', 'bras'], length: ['longueur', 'long', 'hauteur'],
  };
  const KEY = Object.fromEntries(Object.entries(WORDS).flatMap(([key, words]) => words.map((w) => [w, key])));
  const UNITS = { zero: 0, un: 1, une: 1, deux: 2, trois: 3, quatre: 4, cinq: 5, six: 6, sept: 7, huit: 8, neuf: 9, dix: 10, onze: 11,
    douze: 12, treize: 13, quatorze: 14, quinze: 15, seize: 16, vingt: 20, vingts: 20, trente: 30, quarante: 40, cinquante: 50,
    soixante: 60, septante: 70, huitante: 80, octante: 80, nonante: 90, cent: 100, cents: 100 };
  const MIN = 5, MAX = 250;

  const plain = (text) => String(text).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

  /** Écrit les nombres dits en lettres avec des chiffres : « quatre-vingt-dix-huit et demi » devient « 98.5 ». */
  function tokens(text) {
    const words = plain(text).replace(/(\d)[.,](\d)/g, '$1.$2').replace(/(\d)([a-z])/g, '$1 $2').match(/\d+(?:\.\d+)?|[a-z]+/g) || [];
    const out = [];
    let value = null, last = null;
    const flush = () => { if (value !== null) out.push(value); value = null; last = null; };
    for (let i = 0; i < words.length; i++) {
      const w = words[i], next = words[i + 1];
      const said = /^\d/.test(w) ? Number(w) : null;
      const previous = out[out.length - 1];
      if (said !== null) {
        flush();
        out.push(said);
      } else if (w in UNITS) {
        const n = UNITS[w];
        if (value === null) value = n;
        else if (n === 100) value = value === 0 ? 100 : value * 100;
        else if (n === 20 && last === 4) value += 76;
        // « trente » puis « quarante » : deux mesures à la suite, pas une somme.
        else if (n < last || (last === 100 && n < 100)) value += n;
        else if (last === 20 && value % 100 === 80 && n < 20) value += n;
        else { flush(); value = n; }
        last = n;
      } else if (w === 'et' && (next === 'demi' || next === 'demie') && (value !== null || typeof previous === 'number')) {
        if (value !== null) { value += 0.5; flush(); } else out[out.length - 1] += 0.5;
        i++;
      } else if (w === 'et' && value !== null && (next === 'un' || next === 'une' || next === 'onze')) {
        continue;
      } else if ((w === 'virgule' || w === 'point') && (value !== null || typeof previous === 'number') && (UNITS[next] < 10 || /^\d$/.test(next || ''))) {
        const tenth = (UNITS[next] ?? Number(next)) / 10;
        if (value !== null) { value += tenth; flush(); } else out[out.length - 1] += tenth;
        i++;
      } else if (w === 'm' || w === 'metre' || w === 'metres') {
        flush();
        if (typeof out[out.length - 1] === 'number') { out[out.length - 1] *= 100; out.push('metre'); }
      } else { flush(); out.push(w); }
    }
    flush();
    // « 1 mètre 20 » : le nombre qui suit complète les mètres.
    return out.reduce((list, t, i) => {
      if (t === 'metre') return list;
      if (typeof t === 'number' && out[i - 1] === 'metre' && t < 100) list[list.length - 1] += t;
      else list.push(t);
      return list;
    }, []);
  }

  /** { found: {chest: 98, …}, doubts: ['300'] } ; le dernier chiffre dit pour une mesure est gardé. */
  function read(text) {
    const found = {}, doubts = [];
    let pending = null, last = null, fix = false;
    for (const t of tokens(text)) {
      if (typeof t === 'number') {
        const key = pending || (fix ? last : null), value = Math.round(t * 10) / 10;
        if (key && value >= MIN && value <= MAX) { found[key] = value; last = key; } else doubts.push(String(value).replace('.', ','));
        pending = null;
        fix = false;
      } else if (KEY[t]) {
        // « longueur de manche », « manche, longueur 60 » : la partie du corps l'emporte sur « longueur ».
        if (KEY[t] !== 'length' || !pending) pending = KEY[t];
      } else if (['non', 'pardon', 'plutot'].includes(t)) fix = true;
    }
    return { found, doubts };
  }

  const isMeasure = (field) => field.type === 'number' && field.unit === 'cm' && field.key in WORDS;

  const day = (key) => { const [y, m, d] = key.split('-').map(Number); return new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(y, m - 1, d)); };
  const cm = (value) => `${String(value).replace('.', ',')} cm`;
  /** Un seul jour : il est dit une fois. Plusieurs : chaque mesure porte le sien. */
  function listing(person) {
    const days = [...new Set(person.values.map((v) => v.on))];
    const rows = person.values.map((v) => `<li>${esc(v.label)} : <strong>${cm(v.value)}</strong>${days.length > 1 ? ` <small>(${day(v.on)})</small>` : ''}</li>`).join('');
    return `${days.length === 1 ? `<p class="muted small">Notées le ${day(days[0])}</p>` : ''}<ul>${rows}</ul>`;
  }
  const isOld = (person) => person.values.some((v) => Date.now() - new Date(v.on).getTime() > 183 * 86400000);

  const html = `<section class="field-wide known-measures" data-known role="status" aria-live="polite" hidden></section><section class="field-wide desk-voice" data-voice>
      <button type="button" class="ghost" data-voice-start>🎙️ Dicter les mesures</button>
      <div data-voice-panel hidden>
        <p class="muted small" data-voice-help></p>
        <label class="field"><span>Ce qui a été dit</span><textarea data-voice-text rows="3" maxlength="600" placeholder="poitrine 98, taille 82, hanches 104"></textarea></label>
        <p data-voice-result role="status" aria-live="polite"></p>
        <label class="desk-check" data-voice-check hidden><input type="checkbox"><span>J’ai relu les mesures</span></label>
      </div></section>`;

  /** Branche la dictée sur un formulaire qui contient les champs de mesure. */
  function wire(box, fields) {
    const root = box.querySelector('[data-voice]');
    if (!root) return;
    const part = (name) => root.querySelector(`[data-voice-${name}]`);
    known(box, fields, confirm);
    const start = part('start'), text = part('text'), check = part('check'), tick = check.querySelector('input');
    const input = (key) => box.querySelector(`[data-trade-field="${key}"]`);
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const byKeyboard = 'Touchez le micro du clavier de votre téléphone, puis dites par exemple : « poitrine 98, taille 82, hanches 104 ».';
    let recognition = null, guard = 0, reused = false;
    /** Mesures reprises de la fiche : à relire, comme les mesures dictées. */
    function confirm() {
      reused = true;
      part('panel').hidden = false;
      check.hidden = false;
      tick.required = true;
      tick.checked = false;
      help('Le client a pu changer : relisez, puis corrigez ce qu’il faut ou dictez les nouveaux chiffres.');
    }

    function fill() {
      const { found, doubts } = read(text.value);
      const done = fields.filter((f) => f.key in found);
      for (const f of done) { input(f.key).value = found[f.key]; input(f.key).closest('.field').classList.add('said'); }
      part('result').innerHTML = (done.length ? `<strong>${done.map((f) => `${esc(f.label)} : ${String(found[f.key]).replace('.', ',')} cm`).join('<br>')}</strong>` : '')
        + (doubts.length ? `<br>Pas compris : ${esc(doubts.join(', '))}. Dites le nom de la mesure avant le chiffre.` : '');
      if (done.length || !reused) { check.hidden = !done.length; tick.required = Boolean(done.length); }
      tick.checked = false;
    }
    const help = (message) => { part('help').textContent = message; };
    function stopped() {
      clearTimeout(guard);
      recognition = null;
      start.textContent = '🎙️ Continuer la dictée';
      start.classList.remove('recording');
    }
    function fallback() {
      stopped();
      start.textContent = '🎙️ Dicter les mesures';
      help(byKeyboard);
      text.focus();
    }
    function listen() {
      part('panel').hidden = false;
      if (!Recognition) return fallback();
      const before = text.value.trim();
      const mine = recognition = new Recognition();
      mine.lang = 'fr-FR';
      mine.continuous = true;
      mine.interimResults = true;
      mine.onstart = () => { clearTimeout(guard); help('J’écoute. Dites par exemple : « poitrine 98, taille 82, hanches 104 ».'); };
      mine.onresult = (event) => {
        if (recognition !== mine) return;
        text.value = [before, ...[...event.results].map((r) => r[0].transcript.trim())].filter(Boolean).join(', ').slice(0, 600);
        fill();
      };
      mine.onerror = (event) => { if (recognition === mine && !['no-speech', 'aborted'].includes(event.error)) fallback(); };
      mine.onend = () => { if (recognition === mine) { stopped(); help('Relisez, corrigez au besoin, ou continuez la dictée.'); } };
      start.textContent = '⏹ Terminer';
      start.classList.add('recording');
      help('Autorisez le micro si le téléphone le demande.');
      // Certains téléphones annoncent un micro qui ne démarre jamais.
      guard = setTimeout(() => { if (recognition === mine) { mine.abort(); fallback(); } }, 8000);
      try { mine.start(); } catch { fallback(); }
    }
    start.addEventListener('click', () => { if (recognition) recognition.stop(); else listen(); });
    text.addEventListener('input', fill);
    box.addEventListener('close', () => { const running = recognition; stopped(); running?.abort(); });
  }

  /** Client déjà mesuré : ses dernières mesures sont proposées, jamais mises d'office. */
  function known(box, fields, confirm) {
    const holder = box.querySelector('[data-known]'), f = box.querySelector('form').elements;
    if (!f.customer_name) return;
    let people = [], turn = 0, timer = 0;
    async function look() {
      const mine = ++turn, name = f.customer_name.value.trim(), phone = f.customer_phone.value.trim();
      let found = [];
      if (name || phone) {
        try { found = (await api(`/pwa/measures?name=${encodeURIComponent(name)}&phone=${encodeURIComponent(phone)}`)).people; }
        catch { found = []; } // sans réseau, on prend les mesures comme avant
      }
      if (mine !== turn || !box.isConnected) return;
      people = found;
      holder.hidden = !people.length;
      holder.innerHTML = people.map((p, i) => `<div><h3>Mesures de ${esc(p.person)}</h3>${listing(p)}
        ${isOld(p) ? '<p><strong>Plus de 6 mois : mieux vaut les reprendre.</strong></p>' : ''}
        <button type="button" class="ghost" data-reuse="${i}">Reprendre ces mesures</button></div>`).join('');
    }
    const later = () => { clearTimeout(timer); timer = setTimeout(look, 400); };
    for (const el of [f.customer_name, f.customer_phone]) { el.addEventListener('input', later); el.addEventListener('change', later); }
    holder.addEventListener('click', (event) => {
      const button = event.target.closest('[data-reuse]');
      if (!button) return;
      // Choisir une autre personne remplace tout ; un chiffre tapé à la main est gardé.
      for (const field of fields) {
        const el = box.querySelector(`[data-trade-field="${field.key}"]`), v = people[button.dataset.reuse].values.find((x) => x.key === field.key);
        if (el.value && !el.dataset.reused) continue;
        el.value = v ? v.value : '';
        el.dataset.reused = v ? '1' : '';
        el.closest('.field').classList.toggle('said', Boolean(v));
      }
      confirm();
      toast('Mesures reprises. Relisez-les.');
    });
    for (const field of fields) {
      const el = box.querySelector(`[data-trade-field="${field.key}"]`);
      el.addEventListener('input', () => { el.dataset.reused = ''; });
    }
    if (f.customer_name.value) void look();
  }

  // ---------- Dans la fiche du client ----------

  const sheet = document.getElementById('statementMeasures');
  let opened = 0, card = null;
  const S = () => window.whatzabiServices;
  const measured = () => (S()?.active() && can('sale.price_override') ? S().trade().quote_fields.filter(isMeasure) : []);

  function draw() {
    sheet.hidden = false;
    sheet.innerHTML = `<h3>Mesures</h3>${card.people.map((p, i) => `<div>${card.people.length > 1 || p.person !== card.customer_name ? `<h4>${esc(p.person)}</h4>` : ''}${listing(p)}
      <button type="button" class="ghost" data-measure-edit="${i}">Modifier</button></div>`).join('')}
      <button type="button" class="ghost" data-measure-edit="new">${card.people.length ? 'Mesurer une autre personne' : 'Ajouter ses mesures'}</button>`;
  }
  function edit(person) {
    const fields = measured(), box = S().dialog(person ? `Mesures de ${person.person}` : 'Nouvelles mesures', `
      ${person ? '' : `<label class="field field-wide"><span>Pour qui ?</span><input name="person" maxlength="100" autocomplete="off" required value="${card.people.length ? '' : esc(card.customer_name)}"></label>`}
      ${html}${fields.map((f) => S().fieldHtml(f, person?.values.find((v) => v.key === f.key)?.value ?? '')).join('')}
      <p class="muted small field-wide">Une case vidée efface la mesure. Les commandes déjà enregistrées ne changent pas.</p>`);
    wire(box, fields);
    const id = opened;
    S().onSubmit(box, async () => {
      const given = S().readFields(box);
      const saved = await api('/pwa/measures', { method: 'PUT', body: JSON.stringify({ customer_id: id, person: person?.person || box.querySelector('[name=person]').value,
        values: Object.fromEntries(fields.map((f) => [f.key, given[f.key] === undefined ? null : Number(given[f.key])])) }) });
      toast('Mesures enregistrées');
      if (id === opened) { card = saved; draw(); }
    });
  }
  if (sheet) {
    window.addEventListener('whatzabi:customer', async ({ detail: id }) => {
      opened = id;
      card = null;
      sheet.hidden = true;
      if (!measured().length) return;
      try {
        const found = await api(`/pwa/measures?customer_id=${id}`);
        if (opened === id && found.customer_id) { card = found; draw(); }
      } catch { /* le relevé reste lisible sans les mesures */ }
    });
    sheet.addEventListener('click', (event) => {
      const button = event.target.closest('[data-measure-edit]');
      if (button && card) edit(card.people[button.dataset.measureEdit] || null);
    });
  }

  window.whatzabiMeasures = { read, isMeasure, html, wire };
})();
