// Relevé de compte d'un client : ses ventes, les produits, ce qu'il a payé et ce qu'il reste à payer.
// Ouvert depuis le nom d'un client (liste des clients ou créances) : [data-customer-statement="<id>"].
(() => {
  const CHANNELS = { cash: 'Espèces', mobile_money: 'Mobile Money', card: 'Carte', bank_transfer: 'Virement' };
  const el = (id) => document.getElementById(id);
  let requestId = 0;
  let opener = null;

  const money = (value, currency) =>
    currency && typeof operationMoney === 'function' ? operationMoney(value, currency) : fmt(value);

  function dayLabel(value) {
    if (!value) return '';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' }).format(date);
  }

  function close() {
    requestId += 1;
    const sheet = el('customerStatementSheet');
    if (sheet) sheet.hidden = true;
    if (opener && typeof opener.focus === 'function') opener.focus();
    opener = null;
  }

  function saleBlock(sale) {
    const open = Number(sale.remaining_amount) > 0;
    const late = open && sale.due_date && sale.due_date < localDateKey();
    const lateDays = late ? daysLate(sale.due_date) : 0;
    const state = open
      ? (late
        ? `<span class="receivable-state receivable-overdue">En retard de ${lateDays} jour${lateDays > 1 ? 's' : ''}</span>`
        : '<span class="receivable-state receivable-upcoming">À payer</span>')
      : '<span class="receivable-state statement-paid">Soldée</span>';
    const payments = (sale.payments || []).map((payment) => `
      <li>${esc(dayLabel(payment.paid_at))} · ${esc(CHANNELS[payment.channel] || payment.channel || '')}${payment.reference ? ' · réf. ' + esc(payment.reference) : ''}
        <strong>${money(payment.amount, sale.currency_code)}</strong></li>`).join('');
    const payButton = open && typeof can === 'function' && can('payment.create')
      ? `<button type="button" class="primary statement-pay" data-statement-pay="${sale.id}">Enregistrer un paiement</button>`
      : '';
    return `
      <article class="statement-sale">
        <div class="statement-sale-head">
          <strong>${esc(sale.items_summary || 'Vente #' + sale.sale_number)}</strong>
          ${state}
        </div>
        <small>Vente #${esc(sale.sale_number)} · ${esc(dayLabel(sale.created_at))}${open && sale.due_date ? ' · échéance ' + esc(fmtDueDate(sale.due_date)) : ''}</small>
        <div class="statement-amounts">
          <span>Total <strong>${money(sale.total_amount, sale.currency_code)}</strong></span>
          <span>Payé <strong>${money(sale.paid_amount, sale.currency_code)}</strong></span>
          <span>Reste <strong class="${open ? 'statement-due' : ''}">${money(sale.remaining_amount, sale.currency_code)}</strong></span>
        </div>
        ${payments ? `<ul class="statement-payments">${payments}</ul>` : '<p class="muted small">Aucun paiement enregistré.</p>'}
        ${payButton}
      </article>`;
  }

  function render(data) {
    const customer = data.customer || {};
    el('statementTitle').textContent = customer.name || 'Client';
    el('statementMeta').textContent = customer.phone ? `Tél. ${customer.phone}` : 'Sans téléphone';
    const totals = data.totals || {};
    const currency = (data.sales || []).find((sale) => sale.currency_code)?.currency_code || null;
    el('statementTotals').innerHTML = `
      <div><span>Total acheté</span><strong>${money(totals.sold || 0, currency)}</strong></div>
      <div><span>Déjà payé</span><strong>${money(totals.paid || 0, currency)}</strong></div>
      <div class="${Number(totals.remaining) > 0 ? 'statement-due-box' : ''}"><span>Reste à payer</span><strong>${money(totals.remaining || 0, currency)}</strong></div>`;
    // Les ventes à payer d'abord (échéance la plus proche en premier), puis les ventes soldées.
    const ordered = [...(data.sales || [])].sort((a, b) => {
      const openA = Number(a.remaining_amount) > 0;
      const openB = Number(b.remaining_amount) > 0;
      if (openA !== openB) return openA ? -1 : 1;
      if (openA) return String(a.due_date || '9999').localeCompare(String(b.due_date || '9999'));
      return 0;
    });
    el('statementBody').innerHTML = ordered.length
      ? ordered.map(saleBlock).join('')
      : '<p class="muted empty-state">Aucune vente pour ce client dans cette boutique.</p>';
  }

  async function open(customerId, trigger) {
    const sheet = el('customerStatementSheet');
    if (!sheet || !customerId) return;
    opener = trigger || null;
    const mine = ++requestId;
    window.dispatchEvent(new CustomEvent('whatzabi:customer', { detail: Number(customerId) }));
    el('statementTitle').textContent = 'Relevé de compte';
    el('statementMeta').textContent = '';
    el('statementTotals').innerHTML = '';
    el('statementBody').innerHTML = '<p class="muted">Chargement…</p>';
    sheet.hidden = false;
    el('statementClose')?.focus();
    try {
      const data = await api(`/pwa/customers/${customerId}/statement`);
      if (mine !== requestId) return;
      render(data);
    } catch (error) {
      if (mine !== requestId) return;
      el('statementBody').innerHTML = '<p class="muted">Impossible de charger le relevé pour le moment. Réessaie.</p>';
    }
  }

  document.addEventListener('click', (event) => {
    const trigger = event.target.closest?.('[data-customer-statement]');
    if (trigger) {
      event.preventDefault();
      open(trigger.dataset.customerStatement, trigger);
      return;
    }
    const pay = event.target.closest?.('[data-statement-pay]');
    if (pay) {
      const saleId = Number(pay.dataset.statementPay);
      close();
      if (typeof openReceivablePayment === 'function') openReceivablePayment(saleId);
      return;
    }
    if (event.target === el('customerStatementSheet') || event.target.closest?.('#statementClose')) close();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && el('customerStatementSheet') && !el('customerStatementSheet').hidden) close();
  });

  window.whatzabiCustomerStatement = { open, close };
})();
