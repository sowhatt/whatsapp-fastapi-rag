// whatzabi-smart-calculator-v1
// Calculatrice intelligente : calcul rapide, remises (avec marge et alerte de
// vente à perte) et conversion de devises (yuan, euro, dollar, naira… vers le
// franc CFA), avec frais d'approche pour obtenir un coût de revient.
(() => {
  const panel = document.getElementById('calculator');
  if (!panel) return;

  const el = (id) => document.getElementById(id);
  const num = (value) => {
    const n = Number(String(value ?? '').replace(/\s/g, '').replace(',', '.'));
    return Number.isFinite(n) ? n : 0;
  };
  const shopCurrency = () => state?.currencyContext?.shop_currency || 'XOF';
  const nf = (value, decimals = 0) => new Intl.NumberFormat('fr-FR', {
    minimumFractionDigits: 0, maximumFractionDigits: decimals,
  }).format(Number(value || 0));
  const money = (value) => (typeof fmt === 'function' ? fmt(Math.round(value)) : nf(value) + ' F');
  // Les coûts d'achat ne sont montrés qu'aux rôles qui gèrent le catalogue.
  const canSeeCost = () => typeof can === 'function' && (can('product.update') || can('report.read'));

  // ---------- Onglets ----------
  panel.querySelectorAll('[data-calc-tab]').forEach((button) => {
    button.addEventListener('click', () => {
      const tab = button.dataset.calcTab;
      panel.querySelectorAll('[data-calc-tab]').forEach((b) => b.classList.toggle('active', b === button));
      panel.querySelectorAll('[data-calc-view]').forEach((view) => { view.hidden = view.dataset.calcView !== tab; });
      if (tab === 'discount') fillProducts();
      if (tab === 'currency') fillCurrencies();
    });
  });

  // ---------- 1. Calcul rapide (sans eval) ----------
  let expression = '';
  const display = el('calcDisplay');
  const preview = el('calcPreview');

  // Analyse « a + b × c », avec % : « 100 + 10 % » = 110, « 200 × 15 % » = 30.
  function evaluate(expr) {
    const tokens = expr.replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-')
      .match(/\d+(?:[.,]\d+)?|[+\-*/%]/g);
    if (!tokens) return null;
    const values = []; const ops = [];
    const prec = { '+': 1, '-': 1, '*': 2, '/': 2 };
    const apply = () => {
      const op = ops.pop(); const b = values.pop(); const a = values.pop();
      if (a === undefined || b === undefined) throw new Error('incomplet');
      const bValue = b.percent ? (op === '+' || op === '-' ? a.value * b.value / 100 : b.value / 100) : b.value;
      const result = op === '+' ? a.value + bValue : op === '-' ? a.value - bValue
        : op === '*' ? a.value * bValue : (bValue === 0 ? NaN : a.value / bValue);
      values.push({ value: result, percent: false });
    };
    let expectNumber = true;
    for (const token of tokens) {
      if (/\d/.test(token)) {
        values.push({ value: num(token), percent: false }); expectNumber = false;
      } else if (token === '%') {
        if (values.length) values[values.length - 1].percent = true;
      } else {
        if (expectNumber && token === '-') { values.push({ value: 0, percent: false }); }
        while (ops.length && prec[ops[ops.length - 1]] >= prec[token]) apply();
        ops.push(token); expectNumber = true;
      }
    }
    while (ops.length) apply();
    if (values.length !== 1) return null;
    const last = values[0];
    const value = last.percent ? last.value / 100 : last.value;
    return Number.isFinite(value) ? Math.round(value * 1e6) / 1e6 : null;
  }

  function renderCalc() {
    display.textContent = expression || '0';
    let result = null;
    try { result = evaluate(expression); } catch { result = null; }
    preview.textContent = result === null || !/[+\-×÷%]/.test(expression) ? '' : '= ' + nf(result, 4);
  }

  panel.querySelectorAll('[data-key]').forEach((button) => {
    button.addEventListener('click', () => {
      const key = button.dataset.key;
      if (key === 'C') expression = '';
      else if (key === 'back') expression = expression.slice(0, -1);
      else if (key === '=') {
        let result = null;
        try { result = evaluate(expression); } catch { result = null; }
        expression = result === null ? expression : String(result).replace('.', ',');
      } else {
        const last = expression.slice(-1);
        if (/[+−×÷]/.test(key) && /[+−×÷]/.test(last)) expression = expression.slice(0, -1);
        expression += key;
      }
      renderCalc();
    });
  });
  el('calcCopy')?.addEventListener('click', async () => {
    let result = null;
    try { result = evaluate(expression); } catch { result = null; }
    const text = String(result ?? expression ?? '0');
    try { await navigator.clipboard.writeText(text); toast('Résultat copié : ' + text); }
    catch { toast('Résultat : ' + text); }
  });

  // ---------- 2. Remise ----------
  function fillProducts() {
    const select = el('discountProduct');
    if (!select || select.dataset.filled === String(state?.products?.length || 0)) return;
    const current = select.value;
    select.innerHTML = '<option value="">Saisie libre</option>' + (state?.products || [])
      .map((p) => `<option value="${p.id}">${esc(p.name)} — ${esc(money(p.price))}</option>`).join('');
    select.value = current;
    select.dataset.filled = String(state?.products?.length || 0);
  }

  el('discountProduct')?.addEventListener('change', () => {
    const product = (state?.products || []).find((p) => String(p.id) === el('discountProduct').value);
    if (product) {
      el('discountPrice').value = product.price;
      el('discountCost').value = canSeeCost() ? (product.purchase_price || '') : '';
    }
    renderDiscount();
  });

  function renderDiscount() {
    const price = num(el('discountPrice').value);
    const qty = Math.max(1, num(el('discountQty').value) || 1);
    const mode = el('discountMode').value;
    const raw = num(el('discountValue').value);
    const cost = canSeeCost() ? num(el('discountCost').value) : 0;
    const gross = price * qty;
    let discount = mode === 'percent' ? gross * raw / 100 : mode === 'unit' ? raw * qty : raw;
    const wanted = num(el('discountTarget').value);
    if (wanted > 0 && gross > 0) discount = gross - wanted;   // prix final souhaité → remise déduite
    discount = Math.max(0, Math.min(discount, gross));
    const net = gross - discount;
    const unitNet = net / qty;
    const percent = gross > 0 ? discount / gross * 100 : 0;
    const out = el('discountResult');
    if (!price) { out.innerHTML = '<p class="muted">Saisis un prix pour voir le calcul.</p>'; return; }
    let margin = '';
    if (cost > 0) {
      const costTotal = cost * qty;
      const marginValue = net - costTotal;
      const marginRate = net > 0 ? marginValue / net * 100 : 0;
      margin = marginValue < 0
        ? `<p class="calc-alert">⚠️ Vente à perte : ${esc(money(-marginValue))} sous le coût d'achat (${esc(money(costTotal))}).</p>`
        : `<div class="calc-line"><span>Marge restante</span><strong>${esc(money(marginValue))} (${nf(marginRate, 1)} %)</strong></div>
           <div class="calc-line muted"><span>Remise maximale sans perte</span><span>${esc(money(gross - costTotal))} (${nf(gross > 0 ? (gross - costTotal) / gross * 100 : 0, 1)} %)</span></div>`;
    }
    const rights = typeof can === 'function' && !can('sale.price_override') && discount > 0
      ? '<p class="muted small">À la caisse, une remise sur le prix demande l’accord du gérant ou du propriétaire.</p>' : '';
    out.innerHTML = `
      <div class="calc-line"><span>Total avant remise</span><span>${esc(money(gross))}</span></div>
      <div class="calc-line"><span>Remise accordée</span><span>− ${esc(money(discount))} (${nf(percent, 1)} %)</span></div>
      <div class="calc-line calc-total"><span>À payer</span><strong>${esc(money(net))}</strong></div>
      <div class="calc-line muted"><span>Prix unitaire remisé</span><span>${esc(money(unitNet))}</span></div>
      ${margin}${rights}`;
  }
  ['discountPrice', 'discountQty', 'discountMode', 'discountValue', 'discountCost', 'discountTarget']
    .forEach((id) => el(id)?.addEventListener('input', renderDiscount));
  el('discountMode')?.addEventListener('change', renderDiscount);

  // ---------- 3. Devises ----------
  async function fillCurrencies() {
    const from = el('fxFrom'); const to = el('fxTo');
    if (!from || from.options.length) return;
    let list = state?.currencyContext?.currencies;
    if (!list?.length) {
      try { list = (await api('/pwa/currencies/context')).currencies; } catch { list = []; }
    }
    const options = list.map((c) => `<option value="${esc(c.code)}">${esc(c.code)} — ${esc(c.name)}</option>`).join('');
    from.innerHTML = options; to.innerHTML = options;
    from.value = list.some((c) => c.code === 'CNY') ? 'CNY' : (list[0]?.code || '');
    to.value = shopCurrency();
  }

  panel.querySelectorAll('[data-fx-pair]').forEach((chip) => {
    chip.addEventListener('click', async () => {
      await fillCurrencies();
      const [from, to] = chip.dataset.fxPair.split('-');
      el('fxFrom').value = from; el('fxTo').value = to === 'SHOP' ? shopCurrency() : to;
      el('fxAmount').focus();
    });
  });
  el('fxSwap')?.addEventListener('click', () => {
    const from = el('fxFrom').value; el('fxFrom').value = el('fxTo').value; el('fxTo').value = from;
  });

  el('fxForm')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const out = el('fxResult');
    const amount = num(el('fxAmount').value);
    if (amount <= 0) { out.innerHTML = '<p class="error">Saisis un montant.</p>'; return; }
    out.innerHTML = '<p class="muted">Conversion…</p>';
    try {
      const data = await api('/pwa/currencies/convert', {
        method: 'POST',
        body: JSON.stringify({ amount: String(amount), from_currency: el('fxFrom').value, to_currency: el('fxTo').value }),
      });
      const converted = Number(data.converted_amount);
      const fees = num(el('fxFees').value);
      const qty = Math.max(1, num(el('fxQty').value) || 1);
      const landed = converted * (1 + fees / 100);
      const rate = Number(data.rate);
      const dec = ['XOF', 'XAF'].includes(data.to_currency) ? 0 : 2;
      out.innerHTML = `
        <div class="calc-line calc-total"><span>${esc(nf(amount, 2))} ${esc(data.from_currency)}</span><strong>${esc(nf(converted, dec))} ${esc(data.to_currency)}</strong></div>
        <div class="calc-line muted"><span>Taux</span><span>1 ${esc(data.from_currency)} = ${esc(nf(rate, rate < 1 ? 6 : 3))} ${esc(data.to_currency)}</span></div>
        <div class="calc-line muted"><span>Source</span><span>${esc(data.source)} · ${esc(data.rate_date)}</span></div>
        ${fees > 0 || qty > 1 ? `
        <div class="calc-line"><span>Avec frais d'approche (${nf(fees, 1)} %)</span><strong>${esc(nf(landed, dec))} ${esc(data.to_currency)}</strong></div>
        <div class="calc-line"><span>Coût de revient par unité (${nf(qty)} unités)</span><strong>${esc(nf(landed / qty, dec))} ${esc(data.to_currency)}</strong></div>` : ''}`;
      out.dataset.value = String(Math.round(landed / qty));
    } catch (error) {
      out.innerHTML = '<p class="error">' + esc(error.message || 'Conversion impossible pour le moment.') + '</p>';
    }
  });

  el('fxUseAsCost')?.addEventListener('click', () => {
    const value = el('fxResult').dataset.value;
    if (!value) return toast('Fais d’abord une conversion.');
    el('discountCost').value = value;
    panel.querySelector('[data-calc-tab="discount"]').click();
    toast('Coût de revient reporté dans l’onglet Remise.');
  });

  document.getElementById('moreCalculator')?.addEventListener('click', () => {
    showTab('calculator');
    renderCalc();
    renderDiscount();
    if (el('discountCostField')) el('discountCostField').hidden = !canSeeCost();
  });
})();
