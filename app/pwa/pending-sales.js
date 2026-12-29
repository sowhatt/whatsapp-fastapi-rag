// Ventes faites sans réseau : visibles tant qu'elles ne sont pas parties, avec un reçu
// disponible tout de suite. Simple preuve de vente : ni numéro définitif, ni mention fiscale.
(() => {
  let rows = [];
  let offered = null;

  // La lettre T évite toute confusion avec le numéro définitif (« Vente #12 »).
  const reference = (id) => 'T-' + String(id || '').replace(/-/g, '').slice(0, 6).toUpperCase();
  window.whatzabiSaleReference = reference;

  function details(row) {
    const sale = row.payload;
    const saved = row.receipt || {};
    const lines = saved.lines || sale.items.map((item) => {
      const product = productById(item.product_id);
      return { name: product?.name || 'Produit #' + item.product_id, quantity: item.quantity,
        price: Number(item.unit_price ?? product?.price ?? 0) };
    });
    const total = saved.total ?? lines.reduce((sum, l) => sum + l.price * l.quantity, 0);
    const paid = Number(sale.paid_amount || 0);
    return {
      lines, total, paid, currency: saved.currency || state.currencyContext?.shop_currency || 'XOF',
      customer: saved.customer || 'Vente comptoir', date: sale.occurred_at || row.created_at,
      shop: saved.shop || state.merchant?.active_shop_name || state.merchant?.shop_name || 'Commerce',
      channel: paid > 0 ? channelLabel(sale.payment_channel) : '', due: sale.due_date,
      reference: reference(row.offline_sale_id),
    };
  }

  function receiptText(d) {
    const money = (n) => operationMoney(n, d.currency);
    return [d.shop, 'Reçu de vente', 'Référence : ' + d.reference, 'Date : ' + fmtSaleDate(d.date), 'Client : ' + d.customer, '',
      ...d.lines.map((l) => `${l.quantity} × ${l.name} : ${money(l.price * l.quantity)}`), '',
      'Total : ' + money(d.total), 'Payé : ' + money(d.paid) + (d.channel ? ` (${d.channel})` : ''),
      'Reste : ' + money(d.total - d.paid), ...(d.total > d.paid && d.due ? ['À payer avant le ' + fmtDueDate(d.due)] : []),
      '', 'Reçu par Whatzabi. Ce n’est pas une facture normalisée.'].join('\n');
  }

  function receiptHtml(d) {
    const money = (n) => esc(operationMoney(n, d.currency));
    return `<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
      <title>Reçu ${esc(d.reference)}</title><style>
      body{font-family:Arial,sans-serif;max-width:560px;margin:0 auto;padding:22px;color:#111}h1{font-size:23px;margin:0 0 6px}
      header{border-bottom:2px solid #111;padding-bottom:12px;line-height:1.5}table{width:100%;border-collapse:collapse;margin:16px 0}
      td,th{padding:9px 4px;border-bottom:1px solid #ddd;text-align:left;font-size:14px}td:last-child,th:last-child{text-align:right;white-space:nowrap}
      .t{display:flex;justify-content:space-between;padding:4px 0}.g{font-size:20px;font-weight:700}.m{color:#555;font-size:13px;margin-top:18px}
      </style></head><body><header><h1>${esc(d.shop)}</h1><div>Reçu de vente</div><div>Référence : ${esc(d.reference)}</div>
      <div>${esc(fmtSaleDate(d.date))}</div><div>Client : ${esc(d.customer)}</div></header>
      <table><thead><tr><th>Produit</th><th>Qté</th><th>Total</th></tr></thead><tbody>${d.lines.map((l) =>
        `<tr><td>${esc(l.name)}</td><td>${Number(l.quantity)} × ${money(l.price)}</td><td>${money(l.price * l.quantity)}</td></tr>`).join('')}</tbody></table>
      <div class="t g"><span>Total</span><span>${money(d.total)}</span></div>
      <div class="t"><span>Payé${d.channel ? ' (' + esc(d.channel) + ')' : ''}</span><span>${money(d.paid)}</span></div>
      <div class="t"><span>Reste</span><span>${money(d.total - d.paid)}</span></div>
      ${d.total > d.paid && d.due ? `<div class="t"><span>À payer avant le</span><span>${esc(fmtDueDate(d.due))}</span></div>` : ''}
      <p class="m">Ce reçu confirme la vente. Ce n’est pas une facture normalisée.</p></body></html>`;
  }

  // Le reçu s'affiche dans l'application : aucune fenêtre à ouvrir, donc rien à charger.
  function showReceipt(row) {
    const d = details(row);
    $('pendingReceipt')?.remove();
    const overlay = document.createElement('div');
    overlay.id = 'pendingReceipt';
    overlay.className = 'receipt-overlay';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Reçu de vente');
    overlay.innerHTML = `<div class="receipt-overlay-bar"><button type="button" data-close>Fermer</button>
      <button type="button" data-share>Partager</button><button type="button" data-print>Imprimer</button></div>`;
    const frame = document.createElement('iframe');
    frame.title = 'Reçu de vente';
    frame.srcdoc = receiptHtml(d);
    overlay.append(frame);
    const back = document.activeElement;
    const close = () => { overlay.remove(); document.removeEventListener('keydown', onKey); back?.focus?.(); };
    const onKey = (event) => { if (event.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    overlay.querySelector('[data-close]').onclick = close;
    overlay.querySelector('[data-print]').onclick = () => {
      try { frame.contentWindow.focus(); frame.contentWindow.print(); } catch { toast('Impression indisponible sur cet appareil.'); }
    };
    overlay.querySelector('[data-share]').onclick = async () => {
      const text = receiptText(d);
      try {
        if (navigator.share) return await navigator.share({ title: 'Reçu de vente', text });
        await navigator.clipboard.writeText(text);
        toast('Reçu copié. Vous pouvez le coller dans un message.');
      } catch (error) {
        if (error?.name !== 'AbortError') toast('Partage indisponible sur cet appareil. Montrez l’écran au client.');
      }
    };
    document.body.append(overlay);
    overlay.querySelector('[data-close]').focus();
  }

  const STATUS = { pending: 'En attente du réseau', conflict: 'À vérifier', blocked: 'Bloquée' };
  function render() {
    let box = $('pendingSales');
    if (!box) {
      if (!$('saleList')) return;
      box = document.createElement('section');
      box.id = 'pendingSales';
      box.className = 'pending-sales';
      $('saleList').before(box);
    }
    box.hidden = rows.length === 0;
    box.innerHTML = rows.length ? '<h3>Ventes pas encore envoyées</h3>' + rows.map((row) => {
      const d = details(row);
      return `<article class="item"><div class="item-main"><div class="item-title">${esc(d.lines.map((l) => `${l.quantity} × ${l.name}`).join(', '))}</div>
        <div class="item-meta">${esc(d.reference)} · ${esc(fmtSaleDate(d.date))}<br>${STATUS[row.status] || STATUS.pending}${
          row.status !== 'pending' && row.last_error ? ' : ' + esc(row.last_error) : ''}</div></div>
        <div class="pending-sale-end"><strong class="money">${esc(operationMoney(d.total, d.currency))}</strong>
        <button type="button" class="ghost" data-pending-receipt="${esc(row.offline_sale_id)}">Reçu</button></div></article>`;
    }).join('') : '';
    const notice = $('offlineWaiting'); // dans le bandeau « Pas de réseau »
    if (notice) {
      notice.hidden = rows.length === 0;
      notice.innerHTML = rows.length ? `<strong>${rows.length > 1 ? rows.length + ' ventes pas encore envoyées' : '1 vente pas encore envoyée'}.</strong>
        <button type="button" class="ghost" data-show-pending>Voir ${rows.length > 1 ? 'les ventes' : 'la vente'} et le reçu</button>` : '';
    }
    // Une fois la vente envoyée, son reçu définitif est dans la liste des ventes.
    if (offered && !rows.some((row) => row.offline_sale_id === offered)) {
      offered = null;
      $('pendingOffer')?.remove();
    }
  }

  async function refreshRows() {
    const merchant = state.merchant;
    const all = merchant?.id ? await window.WhatzabiOfflineSales.all().catch(() => []) : [];
    if (merchant !== state.merchant && merchant?.id !== state.merchant?.id) return;
    rows = all.filter((row) => Number(row.merchant_id) === Number(merchant?.id) && Number(row.shop_id) === Number(merchant?.shop_id)
      && (!row.user_id || Number(row.user_id) === Number(merchant?.user_id)))
      .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    render();
  }

  /** Juste après une vente sans réseau : le reçu est proposé en haut de la caisse. */
  function offer(row) {
    offered = row.offline_sale_id;
    $('pendingOffer')?.remove();
    const d = details(row);
    const box = document.createElement('div');
    box.id = 'pendingOffer';
    box.className = 'pending-offer';
    box.innerHTML = `<p><strong>Vente enregistrée sur ce téléphone</strong><br>${esc(operationMoney(d.total, d.currency))} · ${esc(d.reference)}</p>
      <button type="button" data-pending-receipt="${esc(row.offline_sale_id)}">Voir le reçu</button>
      <button type="button" class="ghost" data-offer-close>Vente suivante</button>`;
    $('sales').prepend(box);
    rows = [row, ...rows.filter((r) => r.offline_sale_id !== row.offline_sale_id)];
    render();
    box.scrollIntoView({ block: 'center' });
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-pending-receipt]');
    if (button) {
      const row = rows.find((r) => r.offline_sale_id === button.dataset.pendingReceipt);
      if (row) showReceipt(row);
      else toast('Cette vente est partie. Son reçu est dans la liste des ventes.');
    } else if (event.target.closest('[data-show-pending]')) {
      showTab('sales');
      $('pendingSales')?.scrollIntoView({ block: 'center' });
    } else if (event.target.closest('[data-offer-close]')) $('pendingOffer')?.remove();
  });
  window.addEventListener('whatzabi:offline-sales-changed', () => void refreshRows());
  const baseRender = window.render;
  window.render = function () { baseRender(); void refreshRows(); };
  window.whatzabiPendingSales = { offer, refresh: refreshRows };
})();
