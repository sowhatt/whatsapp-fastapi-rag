// whatzabi-barcode-engine-v1
// Moteur de codes-barres internes : génération en lot des codes manquants
// (EAN-13 préfixe 29, côté serveur), impression d'étiquettes (planche A4 ou
// rouleau 58 mm) et lecture à la caisse par une douchette (scanner USB ou
// Bluetooth qui « tape » le code puis Entrée dans la recherche).
(() => {
  const el = (id) => document.getElementById(id);
  const card = el('barcodeEngineCard');
  let index = null; // { byCode: Map(code → productId), byProduct: Map(productId → [codes]) }

  // ---------- EAN-13 → SVG ----------
  const L = ['0001101', '0011001', '0010011', '0111101', '0100011', '0110001', '0101111', '0111011', '0110111', '0001011'];
  const PARITY = ['LLLLLL', 'LLGLGG', 'LLGGLG', 'LLGGGL', 'LGLLGG', 'LGGLLG', 'LGGGLL', 'LGLGLG', 'LGLGGL', 'LGGLGL'];
  const invert = (bits) => [...bits].map((b) => (b === '1' ? '0' : '1')).join('');
  const checkDigit = (body12) => (10 - ([...body12].reduce((s, d, i) => s + Number(d) * (i % 2 ? 3 : 1), 0) % 10)) % 10;
  function ean13Svg(code) {
    if (!/^\d{13}$/.test(code) || checkDigit(code.slice(0, 12)) !== Number(code[12])) return null;
    let bits = '101';
    [...code.slice(1, 7)].forEach((d, i) => { bits += PARITY[Number(code[0])][i] === 'L' ? L[d] : [...invert(L[d])].reverse().join(''); });
    bits += '01010';
    [...code.slice(7)].forEach((d) => { bits += invert(L[d]); });
    bits += '101';
    const bars = [...bits].map((b, i) => (b === '1' ? `<rect x="${i + 9}" y="0" width="1" height="${[0, 1, 2, 45, 46, 47, 48, 49, 92, 93, 94].includes(i) ? 56 : 50}"/>` : '')).join('');
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 113 64" preserveAspectRatio="xMidYMid meet"><rect width="113" height="64" fill="#fff"/><g fill="#000">${bars}</g><text x="56.5" y="63" font-size="8" text-anchor="middle" font-family="monospace">${code}</text></svg>`;
  }
  window.whatzabiEan13Svg = ean13Svg;

  async function loadIndex(force = false) {
    if (index && !force) return index;
    const rows = await api('/pwa/product-barcodes');
    const byCode = new Map(); const byProduct = new Map();
    for (const row of rows) {
      byCode.set(row.barcode, row.product_id);
      if (!byProduct.has(row.product_id)) byProduct.set(row.product_id, []);
      byProduct.get(row.product_id).push(row.barcode);
    }
    index = { byCode, byProduct };
    return index;
  }

  // Un service ne s'étiquette pas.
  const products = () => ((typeof state !== 'undefined' && state?.products) || []).filter((p) => !p.service);
  const canRead = () => typeof can === 'function' && can('product.read');
  const canWrite = () => typeof can === 'function' && can('product.barcode');

  function syncCard() {
    if (!card) return;
    card.hidden = !canRead();
    if (el('barcodeGenerateMissing')) el('barcodeGenerateMissing').hidden = !canWrite();
  }

  async function refreshStatus() {
    if (!card || card.hidden) return;
    try {
      const idx = await loadIndex(true);
      const missing = products().filter((p) => !idx.byProduct.has(p.id)).length;
      el('barcodeEngineStatus').textContent = missing
        ? `${missing} produit(s) sans code-barres.`
        : 'Tous les produits ont un code-barres.';
    } catch { /* l'écran reste utilisable */ }
  }

  document.addEventListener('click', (event) => {
    if (event.target.closest?.('[data-open-tab="products"]')) { syncCard(); setTimeout(refreshStatus, 300); }
  });

  el('barcodeGenerateMissing')?.addEventListener('click', async () => {
    const button = el('barcodeGenerateMissing');
    button.disabled = true;
    el('barcodeEngineStatus').textContent = 'Génération en cours…';
    try {
      const result = await api('/pwa/product-barcodes/generate', { method: 'POST', body: JSON.stringify({}) });
      await loadIndex(true);
      el('barcodeEngineStatus').textContent = result.count
        ? `${result.count} code(s)-barres créé(s). Vous pouvez imprimer les étiquettes.`
        : 'Tous les produits avaient déjà un code-barres.';
      toast(result.count ? `${result.count} code(s)-barres créé(s)` : 'Aucun code à créer');
    } catch (error) {
      el('barcodeEngineStatus').textContent = error.message || 'Génération impossible.';
    } finally { button.disabled = false; }
  });

  // ---------- Impression ----------
  const dialog = el('barcodePrintDialog');
  function renderPrintList() {
    const query = (el('barcodePrintSearch').value || '').trim().toLowerCase();
    const rows = products().filter((p) => !query || String(p.name).toLowerCase().includes(query));
    el('barcodePrintList').innerHTML = rows.map((p) => {
      const code = index?.byProduct.get(p.id)?.find((c) => /^\d{13}$/.test(c)) || index?.byProduct.get(p.id)?.[0];
      return `<label class="barcode-print-row">
        <input type="checkbox" data-print-product="${p.id}" ${code ? '' : 'disabled'}>
        <span>${esc(p.name)}<small>${code ? esc(code) : 'Pas encore de code : générez-le d’abord'}</small></span>
        <input type="number" min="1" max="200" value="1" data-print-qty="${p.id}" aria-label="Nombre d’étiquettes" ${code ? '' : 'disabled'}>
      </label>`;
    }).join('') || '<p class="muted">Aucun produit.</p>';
    updateSummary();
  }
  function selection() {
    return [...el('barcodePrintList').querySelectorAll('[data-print-product]:checked')].map((box) => {
      const id = Number(box.dataset.printProduct);
      const qty = Math.max(1, Math.min(200, Number(el('barcodePrintList').querySelector(`[data-print-qty="${id}"]`).value) || 1));
      const product = products().find((p) => p.id === id);
      const code = index.byProduct.get(id).find((c) => /^\d{13}$/.test(c)) || index.byProduct.get(id)[0];
      return { product, code, qty };
    });
  }
  function updateSummary() {
    const total = selection().reduce((s, x) => s + x.qty, 0);
    el('barcodePrintSummary').textContent = total ? `${total} étiquette(s) à imprimer.` : 'Cochez les produits à étiqueter.';
    el('barcodePrintGo').disabled = !total;
  }

  el('barcodePrintOpen')?.addEventListener('click', async () => {
    try { await loadIndex(true); } catch (error) { return toast(error.message); }
    el('barcodePrintSearch').value = '';
    renderPrintList();
    dialog.showModal();
  });
  el('barcodePrintSearch')?.addEventListener('input', renderPrintList);
  el('barcodePrintList')?.addEventListener('input', updateSummary);
  el('barcodePrintList')?.addEventListener('change', updateSummary);

  function labelsHtml(items, format, withPrice) {
    const labels = [];
    for (const { product, code, qty } of items) {
      const svg = ean13Svg(code) || `<div class="raw">${esc(code)}</div>`;
      const price = withPrice ? `<div class="price">${esc(typeof fmt === 'function' ? fmt(product.price) : product.price)}</div>` : '';
      for (let i = 0; i < qty; i += 1) labels.push(`<div class="label"><div class="name">${esc(product.name)}</div>${svg}${price}</div>`);
    }
    const css = format === 'roll'
      ? '@page{size:58mm auto;margin:2mm} body{margin:0;width:54mm} .label{height:30mm;page-break-after:always;padding:1mm 0}'
      : '@page{size:A4;margin:8mm} body{margin:0} .sheet{display:grid;grid-template-columns:repeat(3,1fr);grid-auto-rows:35mm;gap:2mm} .label{border:1px dashed #ccc;padding:1.5mm;overflow:hidden}';
    return `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Étiquettes Whatzabi</title><style>
      body{font-family:Arial,sans-serif} .label{display:flex;flex-direction:column;align-items:center;justify-content:center;box-sizing:border-box}
      .label svg{width:100%;height:18mm} .name{font-size:9pt;font-weight:700;text-align:center;max-height:8mm;overflow:hidden}
      .price{font-size:11pt;font-weight:700} .actions{padding:8px;font-family:Arial} @media print{.actions{display:none}} ${css}
    </style></head><body><div class="actions"><button onclick="window.print()">Imprimer / Enregistrer en PDF</button></div>
    <div class="sheet">${labels.join('')}</div></body></html>`;
  }

  el('barcodePrintGo')?.addEventListener('click', (event) => {
    event.preventDefault();
    const items = selection();
    if (!items.length) return;
    const html = labelsHtml(items, el('barcodeFormat').value, el('barcodeWithPrice').value === '1');
    const win = window.open('', '_blank');
    if (!win) return toast('Autorisez l’ouverture de fenêtres pour imprimer.');
    win.document.open(); win.document.write(html); win.document.close();
    dialog.close();
  });

  // ---------- Caisse : douchette ----------
  const search = el('expressSearch');
  search?.addEventListener('keydown', async (event) => {
    if (event.key !== 'Enter') return;
    const code = search.value.replace(/\D/g, '');
    if (code.length < 8 || code.length !== search.value.trim().length) return;
    event.preventDefault();
    try {
      let idx = await loadIndex();
      if (!idx.byCode.has(code)) idx = await loadIndex(true);
      const productId = idx.byCode.get(code);
      if (!productId) return toast('Code-barres inconnu : ' + code);
      window.whatzabiExpressAddScannedProduct?.(productId);
      search.value = '';
      search.dispatchEvent(new Event('input', { bubbles: true }));
      const product = products().find((p) => p.id === productId);
      if (product) toast('Ajouté : ' + product.name);
    } catch (error) { toast(error.message); }
  });

  syncCard();
})();
