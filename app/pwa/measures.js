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

  const html = `<section class="field-wide desk-voice" data-voice>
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
    const start = part('start'), text = part('text'), check = part('check'), tick = check.querySelector('input');
    const input = (key) => box.querySelector(`[data-trade-field="${key}"]`);
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const byKeyboard = 'Touchez le micro du clavier de votre téléphone, puis dites par exemple : « poitrine 98, taille 82, hanches 104 ».';
    let recognition = null, guard = 0;

    function fill() {
      const { found, doubts } = read(text.value);
      const done = fields.filter((f) => f.key in found);
      for (const f of done) { input(f.key).value = found[f.key]; input(f.key).closest('.field').classList.add('said'); }
      part('result').innerHTML = (done.length ? `<strong>${done.map((f) => `${esc(f.label)} : ${String(found[f.key]).replace('.', ',')} cm`).join('<br>')}</strong>` : '')
        + (doubts.length ? `<br>Pas compris : ${esc(doubts.join(', '))}. Dites le nom de la mesure avant le chiffre.` : '');
      check.hidden = tick.required = Boolean(done.length);
      check.hidden = !done.length;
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

  window.whatzabiMeasures = { read, isMeasure, html, wire };
})();
