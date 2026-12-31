(() => {
  // A network-first worker may deliver this script to a cached older document.
  // Do not partially bind the new workflow or send from incompatible markup.
  if (!$('purchasePaymentMode')) {
    const message = 'Une nouvelle version du parcours achat est disponible. Actualise pour continuer ; ton achat en attente est conservé.';
    if ($('purchaseValidationMessage')) $('purchaseValidationMessage').textContent = message;
    else toast(message);
    if ($('purchaseSubmitBtn')) {
      $('purchaseSubmitBtn').textContent = 'Actualiser le parcours achat';
      $('purchaseSubmitBtn').addEventListener('click', () => location.reload());
    }
    return;
  }
  const purchaseCart = new Map();
  let suppliers = [];
  let purchases = [];
  let selectedPayablePurchaseId = null;
  let loadedShopId = null;
  let loadingPurchasingData = false;
  let supplierLoadState = 'idle';
  let supplierLoadId = 0;
  let supplierContext = null;
  let supplierCreationContext = null;
  let creatingSupplier = false;
  let creatingProduct = false;
  let catalogRequest = 0;
  let restoredSupplier = '';
  let restoredProduct = '';
  let draftBlocked = false;
  const businessError = error => {
    if (!error.status) return 'Connexion interrompue ou réponse non confirmée. Ton brouillon est conservé. Reprends l’achat en attente pour vérifier son enregistrement.';
    if (error.status === 422) return 'Vérifie les quantités et montants entiers, le produit et l’échéance. Si le problème persiste, actualise l’application.';
    if (error.status === 401) return 'Reconnecte-toi puis reprends cet achat dans la même boutique. Ton brouillon est conservé.';
    if (error.status === 403) return 'Ton rôle ne permet pas cette action dans cette boutique.';
    if (error.status >= 500) return 'Le serveur n’a pas confirmé l’achat. Reprends l’achat en attente sans en créer un autre.';
    return error.message || 'Impossible de confirmer cet achat. Ton brouillon est conservé.';
  };
  const draftKey = () => 'whatzabi:purchase:draft:v2:' + state.merchant?.id + ':' + state.merchant?.user_id + ':' + state.merchant?.shop_id;
  const draftFields = ['purchaseNewProductName', 'purchaseNewProductUnit', 'purchaseNewProductCost', 'purchaseNewProductPrice', 'purchasePaymentMode', 'purchasePaidAmount', 'purchasePaymentChannel', 'purchasePaymentReference', 'purchaseDueDate', 'purchaseQty', 'purchaseUnitCost', 'purchaseProductSearch'];
  function saveDraft() {
    if (!token || !state.merchant?.shop_id || draftBlocked) return;
    try {
      localStorage.setItem(draftKey(), JSON.stringify({
        selectedProduct: $('purchaseProduct')?.value || restoredProduct, editorOpen: !$('purchaseProductEditor').hidden, newProductOpen: !$('purchaseNewProduct').hidden, lines: [...purchaseCart.values()], supplier: $('purchaseSupplier')?.value || restoredSupplier,
        fields: Object.fromEntries(draftFields.map(id => [id, $(id)?.value || ''])),
      }));
    } catch (_) {
      draftBlocked = true;
      purchaseMessage('Le navigateur ne peut pas conserver le brouillon. Libère de l’espace puis recharge avant d’enregistrer.');
    }
  }
  function restoreDraft() {
    draftBlocked = false;
    if (!token || !state.merchant?.shop_id) return;
    try {
      const raw = localStorage.getItem(draftKey());
      const draft = raw ? JSON.parse(raw) : null;
      if (draft) {
        if (!Array.isArray(draft.lines)) throw new Error('draft');
        for (const line of draft.lines) purchaseCart.set(line.product.id, line);
        for (const id of draftFields) if ($(id) && draft.fields?.[id] !== undefined) $(id).value = draft.fields[id];
        restoredSupplier = draft.supplier || '';
        restoredProduct = draft.selectedProduct || '';
        $('purchaseProductEditor').hidden = !draft.editorOpen;
        $('purchaseNewProduct').hidden = !draft.newProductOpen;
      }
      // Upgrade/reload also recovers the immutable Lot 6.1 pending payload.
      const pending = readPendingPurchase(purchaseStorageKey());
      if (pending) {
        purchaseCart.clear();
        for (const line of pending.payload.items) {
          const product = state.products.find(p => p.id === line.product_id) || {id:line.product_id, name:'Produit #' + line.product_id, unit:'unité'};
          purchaseCart.set(product.id, {product, quantity:line.quantity, unit_cost:line.unit_cost});
        }
        restoredSupplier = String(pending.payload.supplier_id || '');
        $('purchasePaidAmount').value = String(pending.payload.paid_amount);
        $('purchasePaymentMode').value = pending.payload.paid_amount === purchaseTotal() ? 'paid' : pending.payload.paid_amount === 0 ? 'credit' : 'partial';
        $('purchaseDueDate').value = pending.payload.due_date || '';
        if ($('purchaseDate')) $('purchaseDate').value = pending.payload.occurred_at ? localDateKey(new Date(pending.payload.occurred_at)) : localDateKey();
        $('purchasePaymentChannel').value = pending.payload.payment_channel;
        purchaseMessage('Un achat attend confirmation. Reprends-le avec le bouton ci-dessous.');
      }
    } catch (_) {
      draftBlocked = true;
      purchaseMessage('Brouillon ou achat en attente illisible. Contacte le support avant de recommencer.');
    }
  }
  const isLater = () => Boolean($('purchaseLater')?.checked);
  let toReceive = [];
  $('purchaseLater')?.addEventListener('change', () => { renderPurchaseCart(); saveDraft(); });
  // Tant que l'achat est incomplet, le bouton reste inactif et dit pourquoi.
  const lineMissingPrice = (line) => !isLater() && !(Number(line.product.price || 0) > 0) && !(lineSalePrice(line) > 0);
  // Même ordre que purchaseBlockReason : d'abord un prix d'achat manquant, ensuite un prix de vente manquant.
  const firstBlockingLine = () => [...purchaseCart.values()].find((line) => !(Number(line.unit_cost) > 0))
    || [...purchaseCart.values()].find((line) => lineMissingPrice(line));
  function purchaseBlockReason() {
    if (!purchaseCart.size) return 'Ajoute au moins un produit acheté.';
    const unpriced = [...purchaseCart.values()].find((line) => !(Number(line.unit_cost) > 0));
    if (unpriced) return 'Indique le prix d’achat de ' + unpriced.product.name + ' (touche sa ligne pour le modifier).';
    const noSalePrice = isLater() ? null : [...purchaseCart.values()].find((line) => !(Number(line.product.price || 0) > 0) && !(lineSalePrice(line) > 0));
    if (noSalePrice) return 'Indique le prix de vente de ' + noSalePrice.product.name + ' : sans prix, il ne pourra pas être vendu.';
    const remaining = purchaseTotal() - Number($('purchasePaidAmount')?.value || 0);
    if (remaining > 0 && !Number($('purchaseSupplier')?.value)) return 'Choisis ou crée un fournisseur pour le reste à payer.';
    if (remaining > 0 && !$('purchaseDueDate')?.value) return 'Choisis l’échéance du reste à payer.';
    return '';
  }
  function refreshPurchaseSubmit() {
    const button = $('purchaseSubmitBtn');
    if (!button) return;
    const reason = purchaseBlockReason();
    button.disabled = hasPendingPurchase() || draftBlocked || submittingPurchase || !can('purchase.create') || Boolean(reason);
    const hint = $('purchaseSubmitHint');
    if (hint) {
      hint.textContent = hasPendingPurchase() ? '' : reason;
      const blocking = reason && !hasPendingPurchase() ? firstBlockingLine() : null;
      if (blocking && /^Indique le prix/.test(reason)) {
        const go = document.createElement('button');
        go.type = 'button'; go.className = 'ghost purchase-goto'; go.textContent = 'Aller à cette ligne';
        go.dataset.purchaseGoto = String(blocking.product.id);
        hint.append(' ', go);
      }
    }
  }
  function updatePayment() {
    const total = purchaseTotal();
    const mode = $('purchasePaymentMode')?.value || 'partial';
    if (mode === 'paid') $('purchasePaidAmount').value = String(total);
    if (mode === 'credit') $('purchasePaidAmount').value = '0';
    if ($('purchasePaidAmount')) $('purchasePaidAmount').readOnly = mode !== 'partial';
    const remaining = total - Number($('purchasePaidAmount')?.value || 0);
    $('purchasePaymentChannel').closest('label').hidden=Number($('purchasePaidAmount').value)<=0;
    if ($('purchasePaymentReferenceField')) $('purchasePaymentReferenceField').hidden = Number($('purchasePaidAmount').value) <= 0 || !['mobile_money', 'bank_transfer'].includes($('purchasePaymentChannel').value);
    if ($('purchaseRemaining')) $('purchaseRemaining').textContent = money(Math.max(0, remaining));
    if ($('purchaseDueWrap')) $('purchaseDueWrap').hidden = remaining <= 0;
    if ($('purchaseDueDate')) $('purchaseDueDate').required = remaining > 0;
    if ($('purchaseSupplier')) $('purchaseSupplier').required = remaining > 0;
    if ($('purchaseSupplierRequirement')) $('purchaseSupplierRequirement').textContent = remaining > 0 ? '(obligatoire pour le reste à payer)' : '(facultatif si tout est payé)';
    refreshPurchaseSubmit();
  }
  async function loadPurchaseProducts() {
    if (!can('product.read')) return;
    const before = currentContext(), request = ++catalogRequest;
    $('purchaseCatalogStatus').textContent = 'Chargement des produits…';
    try {
      const products = await api('/pwa/products', {cache:'no-store'});
      if (before !== currentContext() || request !== catalogRequest) return;
      state.products = Array.isArray(products) ? products : [];
      syncPurchaseSelectors();
      $('purchaseCatalogStatus').textContent = state.products.length ? '' : 'Aucun produit. Crée un produit absent du catalogue.';
    } catch (_) {
      if (before !== currentContext() || request !== catalogRequest) return;
      $('purchaseCatalogStatus').textContent = 'Catalogue indisponible. Les produits déjà chargés restent utilisables. Actualise les produits pour réessayer.';
    }
  }

  const currentContext = () => JSON.stringify([token, state.merchant?.id, state.merchant?.shop_id]);
  const purchaseMessage = message => {
    if ($('purchaseValidationMessage')) $('purchaseValidationMessage').textContent = message;
    else if (message) toast(message); // An already-open page may still have the old HTML.
  };
  const supplierMessage = message => {
    if ($('supplierCreateStatus')) $('supplierCreateStatus').textContent = message;
  };
  function supplierBusy(busy) {
    for (const id of ['supplierSubmitBtn', 'purchaseSupplierBackBtn']) {
      if ($(id)) $(id).disabled = busy;
    }
  }

  function resetSupplierGuide() {
    supplierCreationContext = null;
    if ($('purchaseSupplierBackBtn')) $('purchaseSupplierBackBtn').hidden = true;
  }

  const money = (value) => fmt(Number(value || 0));
  // Prix de vente proposé : coût + 30 % de marge, arrondi au multiple de 25 supérieur.
  const SALE_MARGIN = 0.3;
  const suggestSalePrice = (cost) => {
    const base = Number(cost || 0);
    return base > 0 ? Math.ceil((base * (1 + SALE_MARGIN)) / 25) * 25 : 0;
  };
  // Prix de vente d'une ligne d'achat : celui que le commerçant a saisi, sinon le prix actuel
  // du catalogue (modifiable à la hausse ou à la baisse). Aucun prix n'est imposé pour un produit neuf.
  const lineSalePrice = (line) => {
    if (line.sale_price === undefined) line.sale_price = Math.max(0, Number(line.product.price || 0));
    return Number(line.sale_price) || 0;
  };
  const marginText = (line) => {
    const price = lineSalePrice(line), cost = Number(line.unit_cost || 0), current = Number(line.product.price || 0);
    if (!(price > 0)) return 'Indique ton prix de vente';
    let text = '';
    if (current > 0 && price !== current) {
      const change = Math.round(((price - current) / current) * 100);
      text = 'Prix actuel ' + money(current) + ' → ' + (change > 0 ? 'hausse de ' : 'baisse de ') + Math.abs(change) + ' % · ';
    }
    if (!(cost > 0)) return text + 'Marge inconnue';
    const pct = Math.round(((price - cost) / cost) * 100);
    return text + (pct < 0 ? 'Vente sous le coût d’achat (' + pct + ' %)' : pct > 300 ? '⚠ Marge très élevée (' + pct + ' %) : vérifie ton prix' : 'Marge ' + pct + ' %');
  };

  function localDateKey(date = new Date()) {
    const yyyy = date.getFullYear();
    const mm = String(date.getMonth() + 1).padStart(2, '0');
    const dd = String(date.getDate()).padStart(2, '0');
    return yyyy + '-' + mm + '-' + dd;
  }

  // R6 : date d'achat facultative. Aujourd'hui (ou vide) = heure du serveur ;
  // un autre jour = midi local de ce jour (reste dans la bonne journée).
  function purchaseOccurredAt() {
    const value = $('purchaseDate')?.value || '';
    if (!value || value === localDateKey()) return null;
    const [y, m, d] = value.split('-').map(Number);
    return new Date(y, m - 1, d, 12, 0, 0).toISOString();
  }
  function resetPurchaseDate() {
    const input = $('purchaseDate');
    if (!input) return;
    input.value = localDateKey();
    input.max = localDateKey();
  }
  resetPurchaseDate();

  function setPurchaseDueDays(days) {
    const input = $('purchaseDueDate');
    if (!input) return;
    const date = new Date();
    date.setDate(date.getDate() + Number(days || 0));
    input.value = localDateKey(date);
    purchaseMessage('');
    input.removeAttribute('aria-invalid');
  }

  function purchaseTotal() {
    return [...purchaseCart.values()].reduce(
      (sum, line) => sum + Number(line.quantity || 0) * Number(line.unit_cost || 0),
      0,
    );
  }

  function syncPurchaseSelectors() {
    const supplierSelect = $('purchaseSupplier');
    const productSelect = $('purchaseProduct');

    if (supplierSelect) {
      const selected = restoredSupplier || supplierSelect.value;
      supplierSelect.innerHTML =
        '<option value="">Sans fournisseur</option>' +
        suppliers
          .map((supplier) =>
            '<option value="' + supplier.id + '">' + esc(supplier.name) + '</option>'
          )
          .join('') +
        (can('supplier.create') ? '<option value="__new__">+ Créer un fournisseur…</option>' : '');
      if ([...supplierSelect.options].some((option) => option.value === selected)) {
        supplierSelect.value = selected;
        restoredSupplier = '';
      }
    }

    if (productSelect) {
      const selected = restoredProduct || productSelect.value;
      productSelect.innerHTML =
        '<option value="">Choisir un produit</option>' +
        state.products
          .filter(product => !product.service && product.name.toLocaleLowerCase().includes(($('purchaseProductSearch')?.value || '').trim().toLocaleLowerCase()))
          .map((product) =>
            '<option value="' + product.id + '">' +
            esc(product.name) + ' · stock ' + sellableStock(product) +
            '</option>'
          )
          .join('');
      if ([...productSelect.options].some((option) => option.value === selected)) {
        productSelect.value = selected;
        restoredProduct = '';
      }
    }
  }

  function syncPurchaseDetailsVisibility() {
    if ($('purchaseDetails')) $('purchaseDetails').hidden = false;
    if ($('purchaseSupplier')) $('purchaseSupplier').disabled = supplierLoadState !== 'ready' || !can('supplier.read');
    if ($('purchaseCreateSupplierBtn')) $('purchaseCreateSupplierBtn').hidden = !can('supplier.create');
    if ($('purchaseCreateProductBtn')) $('purchaseCreateProductBtn').hidden = !can('product.create');
    if ($('purchaseOpenProductsBtn')) $('purchaseOpenProductsBtn').disabled = !can('purchase.create');
    if ($('purchaseRefreshSuppliersBtn')) $('purchaseRefreshSuppliersBtn').disabled = loadingPurchasingData || !can('supplier.read');
    const hint = $('purchaseSupplierHint');
    if (hint) {
      hint.hidden = false;
      hint.textContent = !can('supplier.read') ? 'Ton rôle ne permet pas de consulter les fournisseurs. Le comptant sans fournisseur reste possible.'
        : supplierLoadState === 'error' ? 'Fournisseurs indisponibles. Actualise la liste pour un achat avec fournisseur. Le comptant sans fournisseur reste possible.'
        : supplierLoadState !== 'ready' ? 'Chargement des fournisseurs… Tu peux déjà ajouter tes produits.'
        : !suppliers.length ? 'Aucun fournisseur enregistré. Facultatif si tout est payé ; sinon ajoute un fournisseur ou contacte un responsable, puis actualise.'
        : 'Facultatif si tout est payé. Fournisseur et échéance obligatoires pour un reste à payer.';
    }
  }

  function onPurchaseSupplierChanged() {
    setTimeout(refreshPurchaseSubmit, 0);
    if ($('purchaseSupplier')?.value === '__new__') {
      $('purchaseSupplier').value = '';
      $('purchaseCreateSupplierBtn')?.click();
      $('purchaseNewSupplier')?.scrollIntoView?.({block: 'center'});
    }
    restoredSupplier = '';
    saveDraft();
    syncPurchaseDetailsVisibility();
  }

  // Variation par rapport au coût moyen actuel du produit (alerte si hausse ou baisse notable).
  function purchaseCostChange(line) {
    const current = Number(line.product.purchase_price || 0);
    const next = Number(line.unit_cost || 0);
    if (!current || !next || current === next) return '';
    const pct = Math.round(((next - current) / current) * 100);
    if (pct === 0) return '';
    const word = pct > 0 ? 'hausse' : 'baisse';
    return '<span class="purchase-cost-change' + (Math.abs(pct) >= 20 ? ' warn' : '') + '">Coût moyen actuel ' + money(current) + ' → ' + word + ' de ' + Math.abs(pct) + ' %</span>';
  }
  function renderPurchaseCart() {
    const box = $('purchaseCart');
    if (!box) return;

    const lines = [...purchaseCart.values()];
    box.innerHTML = lines.length
      ? lines.map((line) => {
          const lineTotal = Number(line.quantity) * Number(line.unit_cost);
          return `
            <article class="purchase-line${lineMissingPrice(line) ? ' missing-price' : ''}" data-purchase-line="${line.product.id}">
              <div>
                <strong>${esc(line.product.name)}</strong>
                <span>${line.quantity} ${esc(line.product.unit || "unité")} × ${money(line.unit_cost)}</span>
                ${Number(line.unit_cost) > 0 ? '' : `<label class="purchase-sale-price purchase-cost-input">Prix d’achat (unitaire)
                  <input type="number" inputmode="numeric" min="0" step="1" placeholder="Prix d’achat" data-purchase-unit-cost="${line.product.id}" value="">
                  <small>Non lu sur la facture : indique-le ici.</small>
                </label>`}
                ${purchaseCostChange(line)}
                ${isLater() ? '<small class="muted">Prix de vente à indiquer à l’approvisionnement.</small>' : `<label class="purchase-sale-price">Prix de vente
                  <input type="number" inputmode="numeric" min="0" step="1" placeholder="Prix de vente" data-purchase-sale-price="${line.product.id}" value="${lineSalePrice(line) > 0 ? lineSalePrice(line) : ''}">
                  <small data-purchase-margin="${line.product.id}">${esc(marginText(line))}</small>
                </label>
                ${suggestSalePrice(line.unit_cost) > 0 && suggestSalePrice(line.unit_cost) !== lineSalePrice(line)
                  ? `<button type="button" class="ghost purchase-suggest" data-purchase-suggest="${line.product.id}">Suggestion : ${money(suggestSalePrice(line.unit_cost))} (coût + 30 %)</button>` : ''}`}
              </div>
              <div class="purchase-line-end">
                <strong data-purchase-line-total="${line.product.id}">${money(lineTotal)}</strong>
                <button type="button" class="ghost" data-purchase-edit="${line.product.id}">Modifier</button>
                <button type="button" class="ghost" data-purchase-remove="${line.product.id}">Retirer</button>
              </div>
            </article>
          `;
        }).join('')
      : '<p class="muted empty-state">Aucun produit pour l’instant. Commence par « Ajouter un produit » ou « Scanner ».</p>';

    $('purchaseTotal').textContent = money(purchaseTotal());

    if ($('purchasePaidAmount')) $('purchasePaidAmount').max = String(purchaseTotal());
    updatePayment();
  }

  function supplierName(id) {
    if (!id) return 'Sans fournisseur';
    return suppliers.find((supplier) => Number(supplier.id) === Number(id))?.name || 'Fournisseur';
  }

  function purchaseStatusLabel(status) {
    const labels = {
      paid: 'Payé',
      credit: 'À crédit',
      partial: 'Partiel',
      cancelled: 'Annulé',
    };
    return labels[status] || status || '';
  }

  function renderSupplierDebtDashboard() {
    const card = $('statSupplierDebtCard');
    const totalEl = $('statSupplierDebt');
    const countEl = $('statSupplierDebtCount');

    if (!card || !totalEl || !countEl) return;

    const allowed = can('supplier.read') && can('purchase.read');
    card.hidden = !allowed;
    if (!allowed) return;

    // purchases is already scoped by the backend to the active shop.
    const openPurchases = purchases.filter((purchase) =>
      Number(purchase.remaining_amount || 0) > 0 &&
      String(purchase.status) !== 'cancelled'
    );

    const totalDebt = openPurchases.reduce(
      (sum, purchase) => sum + Number(purchase.remaining_amount || 0),
      0,
    );

    const supplierIds = new Set(
      openPurchases
        .map((purchase) => Number(purchase.supplier_id || 0))
        .filter((id) => id > 0)
    );

    totalEl.textContent = money(totalDebt);
    countEl.textContent =
      supplierIds.size +
      (supplierIds.size > 1 ? ' fournisseurs' : ' fournisseur');
  }

  function renderSupplierWorkspace() {
    if ($('supplierCount')) $('supplierCount').textContent = String(suppliers.length);
    if ($('supplierDebtTotal')) {
      $('supplierDebtTotal').textContent = money(
        purchases.filter(p=>p.status!=='cancelled').reduce((sum,p)=>sum+Number(p.remaining_amount||0),0)
      );
    }

    if ($('supplierCreateCard')) {
      $('supplierCreateCard').hidden = !can('supplier.create');
    }

    if ($('supplierList')) {
      $('supplierList').innerHTML = suppliers.length
        ? suppliers.map((supplier) => {
            const debt=purchases.filter(p=>p.supplier_id===supplier.id && p.status!=='cancelled').reduce((n,p)=>n+Number(p.remaining_amount||0),0);
            return `
              <article class="item">
                <div class="item-main">
                  <div class="item-title">${esc(supplier.name)}</div>
                  <div class="item-meta">${esc(supplier.phone || 'Sans téléphone')}</div>
                </div>
                ${debt > 0 && can('supplier_payment.create')
                  ? '<button type="button" class="debt-link" data-supplier-debt="' + supplier.id + '">Dette ' + money(debt) + ' ›</button>'
                  : '<div class="money">Dette ' + money(debt) + '</div>'}
              </article>
            `;
          }).join('')
        : '<p class="muted empty-state">Aucun fournisseur.</p>';
    }
  }

  function renderPurchases() {
    const today = localDateKey();

    if ($('purchaseList')) {
      $('purchaseList').innerHTML = purchases.length
        ? purchases.map((purchase) => `
            <article class="purchase-history-row">
              <div>
                <strong>${esc(supplierName(purchase.supplier_id))}</strong>
                <span>Achat #${purchase.id} · ${esc(purchaseStatusLabel(purchase.status))}</span>
                ${purchase.reception_mode === 'separate' && String(purchase.status) !== 'cancelled' ? (Number(purchase.pending_quantity || 0) > 0 ? `<span class="receive-pending">${purchase.pending_quantity} à approvisionner</span>` : '<span class="receive-done">Entièrement approvisionné</span>') : ''}
                <small>${purchase.created_at ? esc(fmtSaleDate(purchase.created_at)) : ''}</small>
              </div>
              <div class="purchase-line-end">
                <strong>${operationMoney(purchase.total_amount,purchase.currency_code)}</strong>
                <small>Reste ${operationMoney(purchase.remaining_amount,purchase.currency_code)}</small>
                ${String(purchase.status) === 'cancelled' && Number(purchase.refundable_amount || 0) > 0 ? `<small class="purchase-refundable">À récupérer auprès du fournisseur : ${operationMoney(purchase.refundable_amount,purchase.currency_code)}</small>` : ''}
                <button type="button" data-purchase-receipt="${purchase.id}">Consulter le reçu</button>
              </div>
            </article>
          `).join('')
        : '<p class="muted empty-state">Aucun achat.</p>';
    }

    const payables = purchases
      .filter((purchase) =>
        Number(purchase.remaining_amount || 0) > 0 &&
        String(purchase.status) !== 'cancelled'
      )
      .sort((a, b) => {
        const dueA = a.due_date || '9999-12-31';
        const dueB = b.due_date || '9999-12-31';
        if (dueA !== dueB) return dueA.localeCompare(dueB);
        return Number(b.id) - Number(a.id);
      });

    if ($('supplierPayablesList')) {
      $('supplierPayablesList').innerHTML = payables.length
        ? payables.map((purchase) => {
            const overdue = purchase.due_date && purchase.due_date < today;
            const dueToday = purchase.due_date === today;
            const badge = overdue
              ? '<span class="receivable-state receivable-overdue">En retard</span>'
              : dueToday
                ? '<span class="receivable-state receivable-today">Aujourd’hui</span>'
                : '<span class="receivable-state receivable-upcoming">À venir</span>';

            return `
              <article class="receivable-row">
                <div class="receivable-main">
                  <div class="receivable-title">
                    <strong>${esc(supplierName(purchase.supplier_id))}</strong>
                    ${badge}
                  </div>
                  <span>Achat #${purchase.id} · échéance ${esc(fmtDueDate(purchase.due_date))}</span>
                  <small>Total ${operationMoney(purchase.total_amount,purchase.currency_code)} · payé ${operationMoney(purchase.paid_amount,purchase.currency_code)}</small>
                </div>
                <div class="receivable-end">
                  <strong>${operationMoney(purchase.remaining_amount,purchase.currency_code)}</strong>
                  ${can('supplier_payment.create')
                    ? '<button type="button" class="primary receivable-pay-btn" data-supplier-pay="' + purchase.id + '">Payer</button>'
                    : ''}
                </div>
              </article>
            `;
          }).join('')
        : '<p class="muted empty-state">Aucune dette fournisseur ouverte.</p>';
    }
  }

  async function loadPurchasingData() {
    if (!token) return false;
    const before = currentContext();
    const requestId = ++supplierLoadId;
    loadingPurchasingData = true;
    supplierLoadState = 'loading';
    syncPurchaseDetailsVisibility();
    try {
      const results = await Promise.allSettled([
        can('supplier.read') ? api('/pwa/suppliers', {cache:'no-store'}) : Promise.resolve([]),
        can('purchase.read') ? api('/pwa/purchases') : Promise.resolve([]),
        can('purchase.read') ? api('/pwa/purchases/to-receive', {cache:'no-store'}) : Promise.resolve([]),
      ]);
      if (requestId !== supplierLoadId || before !== currentContext()) return false;
      if (results[0].status === 'rejected') throw results[0].reason;
      suppliers = results[0].value || [];
      if (results[1].status === 'fulfilled') purchases = results[1].value || [];
      else toast('Fournisseurs actualisés. Historique des achats indisponible.');
      toReceive = results[2]?.status === 'fulfilled' && Array.isArray(results[2].value) ? results[2].value : [];
      loadedShopId = state.merchant?.shop_id ?? null;
      supplierLoadState = 'ready';
      syncPurchaseSelectors();
      renderSupplierWorkspace();
      renderSupplierDebtDashboard();
      renderPurchases();
      renderToReceive();
      renderPurchaseCart();
      return true;
    } catch (error) {
      if (requestId !== supplierLoadId || before !== currentContext()) return false;
      supplierLoadState = 'error';
      toast(error.message || 'Impossible de charger les achats.');
      return false;
    } finally {
      if (requestId === supplierLoadId) {
        loadingPurchasingData = false;
        syncPurchaseDetailsVisibility();
        renderPendingPurchase();
      }
    }
  }

  // UX backport on the Railway purchase contract: opening only performs reads.
  function openPurchaseForm() {
    if (!can('purchase.create')) return toast('Ton rôle ne permet pas de créer un achat.');
    if (!token || !state.merchant?.shop_id) return toast('Sélectionne une boutique et reconnecte-toi.');
    const before = currentContext();
    showTab('purchases');
    requestAnimationFrame(() => {
      if (before !== currentContext() || !$('purchases')?.classList.contains('active')) return;
      $('purchaseFormTitle')?.focus({preventScroll:true});
      $('purchaseFormTitle')?.scrollIntoView({behavior:'smooth', block:'start'});
    });
    if (!loadingPurchasingData) void loadPurchasingData();
    void loadPurchaseProducts();
  }
  $('quickAddPurchase')?.addEventListener('click', openPurchaseForm);

  $('purchaseRefreshSuppliersBtn')?.addEventListener('click', () => loadPurchasingData());

  // Création du fournisseur DANS l'écran d'achat : la liste des produits reste sous les yeux.
  // Si un fournisseur du même nom existe déjà, il est sélectionné au lieu d'être recréé.
  const normalizeSupplierName = (value) => String(value || '')
    .normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
  const newSupplierStatus = (message) => {
    if ($('purchaseNewSupplierStatus')) $('purchaseNewSupplierStatus').textContent = message;
  };
  const selectPurchaseSupplier = (supplierId, message) => {
    $('purchaseSupplier').value = String(supplierId);
    syncPurchaseDetailsVisibility();
    onPurchaseSupplierChanged();
    $('purchaseNewSupplier').hidden = true;
    newSupplierStatus('');
    purchaseMessage(message);
    saveDraft();
  };

  $('purchaseCreateSupplierBtn')?.addEventListener('click', () => {
    if (!can('supplier.create')) return toast('Permission insuffisante.');
    if (!$('purchaseNewSupplier')) return;
    $('purchaseNewSupplier').hidden = false;
    newSupplierStatus('');
    $('purchaseNewSupplierName').focus();
  });

  $('purchaseCancelSupplierBtn')?.addEventListener('click', () => {
    if (creatingSupplier) return;
    $('purchaseNewSupplier').hidden = true;
    newSupplierStatus('');
    $('purchaseCreateSupplierBtn')?.focus();
  });

  $('purchaseSaveSupplierBtn')?.addEventListener('click', async () => {
    if (!can('supplier.create')) return toast('Permission insuffisante.');
    if (creatingSupplier) return;
    const name = $('purchaseNewSupplierName').value.trim();
    const phone = $('purchaseNewSupplierPhone').value.trim();
    if (!name) {
      newSupplierStatus('Renseigne le nom du fournisseur.');
      return $('purchaseNewSupplierName').focus();
    }
    const existing = suppliers.find((item) => normalizeSupplierName(item.name) === normalizeSupplierName(name));
    if (existing) {
      $('purchaseNewSupplierName').value = '';
      $('purchaseNewSupplierPhone').value = '';
      return selectPurchaseSupplier(existing.id, `Fournisseur existant sélectionné : ${existing.name}.`);
    }
    const before = currentContext();
    creatingSupplier = true;
    $('purchaseSaveSupplierBtn').disabled = true;
    newSupplierStatus('Création du fournisseur…');
    try {
      const supplier = await api('/pwa/suppliers', {
        method: 'POST',
        body: JSON.stringify({ name, phone: phone || null, debt: 0 }),
      });
      if (before !== currentContext()) return;
      $('purchaseNewSupplierName').value = '';
      $('purchaseNewSupplierPhone').value = '';
      const loaded = await loadPurchasingData();
      if (before !== currentContext()) return;
      if (loaded && suppliers.some((item) => item.id === supplier.id)) {
        selectPurchaseSupplier(supplier.id, 'Fournisseur créé et sélectionné. Poursuis ton achat.');
      } else {
        newSupplierStatus('Fournisseur créé. Actualise les fournisseurs pour le sélectionner ; ne le recrée pas.');
      }
      toast('Fournisseur ajouté.');
    } catch (error) {
      if (before !== currentContext()) return;
      newSupplierStatus(error.status ? error.message : 'Création non confirmée. Actualise les fournisseurs avant de réessayer.');
    } finally {
      creatingSupplier = false;
      $('purchaseSaveSupplierBtn').disabled = false;
    }
  });

  $('purchaseSupplierBackBtn')?.addEventListener('click', () => {
    if (creatingSupplier) return;
    resetSupplierGuide();
    showTab('purchases');
  });

  $('supplierForm')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!can('supplier.create')) return toast('Permission insuffisante.');
    if (creatingSupplier) return;
    if (!$('supplierName').value.trim()) {
      supplierMessage('Renseigne le nom du fournisseur.');
      return $('supplierName').focus();
    }
    const before = currentContext();
    const guided = supplierCreationContext === before;
    creatingSupplier = true;
    supplierBusy(true);
    supplierMessage('Création du fournisseur…');
    try {
      const supplier = await api('/pwa/suppliers', {
        method: 'POST',
        body: JSON.stringify({
          name: $('supplierName').value.trim(),
          phone: $('supplierPhone').value.trim() || null,
          debt: 0,
        }),
      });
      if (before !== currentContext()) return;
      event.target.reset();
      // A confirmed creation is not a failed write if the subsequent read fails.
      supplierMessage('Fournisseur ajouté.');
      const loaded = await loadPurchasingData();
      if (before !== currentContext()) return;
      if (guided && supplierCreationContext === before) {
        resetSupplierGuide();
        showTab('purchases');
        const selectable = loaded && suppliers.some(item => item.id === supplier.id);
        $('purchaseSupplier').value = selectable ? String(supplier.id) : '';
        syncPurchaseDetailsVisibility();
        if (selectable) onPurchaseSupplierChanged();
        if (before !== currentContext()) return;
        purchaseMessage(selectable
          ? 'Fournisseur ajouté. Poursuis ton achat.'
          : 'Fournisseur ajouté. Actualise les fournisseurs pour le sélectionner ; ne le recrée pas.');
      }
      toast('Fournisseur ajouté.');
    } catch (error) {
      if (before !== currentContext()) return;
      supplierMessage(error.status
        ? error.message
        : 'Création non confirmée. Actualise la liste avant de réessayer.');
      toast(error.message);
    } finally {
      creatingSupplier = false;
      supplierBusy(false);
    }
  });

  $('purchaseSupplier')?.addEventListener('change', onPurchaseSupplierChanged);

  $('purchaseAddLineBtn')?.addEventListener('click', () => {
    if (!can('purchase.create')) return;
    if (hasPendingPurchase()) return purchaseMessage('Reprends d’abord l’achat en attente.');
    const productId = Number($('purchaseProduct').value);
    const product = state.products.find((item) => Number(item.id) === productId);
    const quantity = Number($('purchaseQty').value);
    const unitCost = Number($('purchaseUnitCost').value);

    if (!product) return toast('Choisis un produit.');
    if (!Number.isSafeInteger(quantity) || quantity <= 0) return purchaseMessage('Saisis une quantité entière supérieure à zéro.');
    if (!Number.isSafeInteger(unitCost) || unitCost <= 0) return purchaseMessage('Saisis le prix d’achat réel : 0 fausserait le coût moyen du produit.');

    const previous = purchaseCart.get(product.id);
    if (previous && previous.unit_cost !== unitCost) return purchaseMessage('Ce produit est déjà dans l’achat avec un autre prix. Retire sa ligne pour modifier le prix.');
    purchaseCart.set(product.id, {
      product,
      quantity: quantity + (previous?.quantity || 0),
      unit_cost: unitCost,
    });

    $('purchaseQty').value = '1';
    $('purchaseUnitCost').value = String(product.purchase_price || 0);
    renderPurchaseCart();
    saveDraft();
    const waiting = toReceive.find((group) => Number(group.product_id) === Number(product.id));
    purchaseMessage(waiting
      ? 'Attention : ' + waiting.total + ' ' + (product.unit || 'unité') + ' de ' + product.name + ' sont déjà achetés et pas encore approvisionnés. Vérifie qu’il ne s’agit pas d’un doublon.'
      : 'Produit ajouté à l’achat.');
  });

  $('purchaseProduct')?.addEventListener('change', () => {
    const product = state.products.find(
      (item) => Number(item.id) === Number($('purchaseProduct').value)
    );
    if (product) $('purchaseUnitCost').value = String(product.purchase_price || 0);
    if ($('purchaseUnit')) $('purchaseUnit').textContent = product?.unit || 'unité';
    saveDraft();
  });

  document.addEventListener('input', (event) => {
    const input = event.target.closest?.('[data-purchase-sale-price]');
    if (!input) return;
    const line = purchaseCart.get(Number(input.dataset.purchaseSalePrice));
    if (!line) return;
    line.sale_price = Math.max(0, Math.floor(Number(input.value) || 0));
    const hint = input.parentElement.querySelector('[data-purchase-margin]');
    if (hint) hint.textContent = marginText(line);
    input.closest(".purchase-line")?.classList.toggle("missing-price", lineMissingPrice(line));
    saveDraft();
    refreshPurchaseSubmit();
  });

  document.addEventListener('input', (event) => {
    const input = event.target.closest?.('[data-purchase-unit-cost]');
    if (!input) return;
    const line = purchaseCart.get(Number(input.dataset.purchaseUnitCost));
    if (!line) return;
    line.unit_cost = Math.max(0, Math.floor(Number(input.value) || 0));
    const article = input.closest('.purchase-line');
    const total = article?.querySelector('[data-purchase-line-total]');
    if (total) total.textContent = money(Number(line.quantity) * Number(line.unit_cost));
    const hint = article?.querySelector('[data-purchase-margin]');
    if (hint) hint.textContent = marginText(line);
    if ($('purchaseTotal')) $('purchaseTotal').textContent = money(purchaseTotal());
    if ($('purchasePaidAmount')) $('purchasePaidAmount').max = String(purchaseTotal());
    saveDraft();
    updatePayment();
  });

  // Les prix de vente validés à l'achat deviennent ceux du catalogue.
  async function applySalePrices() {
    for (const line of [...purchaseCart.values()]) {
      const price = lineSalePrice(line);
      if (!(price > 0) || price === Number(line.product.price || 0) || !can('product.update')) continue;
      try {
        const updated = await api('/pwa/products/' + line.product.id, {method: 'PATCH', body: JSON.stringify({price})});
        const known = state.products.find((item) => Number(item.id) === Number(line.product.id));
        if (known) known.price = Number(updated?.price ?? price);
        line.product.price = Number(updated?.price ?? price);
      } catch (error) {
        toast('Prix de vente de ' + line.product.name + ' non enregistré : ' + (error.message || 'erreur'));
      }
    }
  }


  // ---- Réception séparée : « À approvisionner » -------------------------------------
  function renderToReceive() {
    const card = $('toReceiveCard');
    if (!card) return;
    const total = toReceive.reduce((sum, group) => sum + Number(group.total || 0), 0);
    card.hidden = !toReceive.length;
    if ($('toReceiveBadge')) $('toReceiveBadge').textContent = total ? String(total) : '';
    $('toReceiveList').innerHTML = toReceive.map((group) => `
      <article class="receive-group" data-receive-product="${group.product_id}">
        <header><strong>${esc(group.name)}</strong>
          <span>${group.total} ${esc(group.unit || 'unité')} à approvisionner</span></header>
        ${group.lines.map((line) => `
          <div class="receive-line" data-receive-line="${line.purchase_item_id}">
            <span>Achat n°${line.purchase_id} · ${line.pending} sur ${line.ordered} · coût ${money(line.unit_cost)}</span>
            <input type="number" inputmode="numeric" min="0" max="${line.pending}" step="1" value="${line.pending}" data-receive-qty="${line.purchase_item_id}" aria-label="Quantité reçue, achat n°${line.purchase_id}">
            <button type="button" class="ghost" data-receive-undelivered="${line.purchase_item_id}" data-pending="${line.pending}">Non livré</button>
          </div>`).join('')}
        <label class="receive-price">Prix de vente
          <input type="number" inputmode="numeric" min="0" step="1" value="${Number(group.price || 0) || ''}" placeholder="Prix" data-receive-price="${group.product_id}"></label>
        <button type="button" class="primary-action" data-receive-product-btn="${group.product_id}">Approvisionner</button>
      </article>`).join('');
  }
  document.addEventListener('click', (event) => {
    const go = event.target.closest('[data-purchase-goto]');
    if (!go) return;
    const line = document.querySelector('[data-purchase-line="' + go.dataset.purchaseGoto + '"]');
    line?.scrollIntoView({behavior: 'smooth', block: 'center'});
    (line?.querySelector('[data-purchase-unit-cost]') || line?.querySelector('[data-purchase-sale-price]'))?.focus({preventScroll: true});
  });
  const receiveMessage = (text) => { if ($('toReceiveMessage')) $('toReceiveMessage').textContent = text || ''; };
  async function sendReceptions(lines, successText) {
    const before = currentContext();
    try {
      await api('/pwa/purchases/receptions', {method: 'POST', body: JSON.stringify({lines})});
      if (before !== currentContext()) return;
      toast(successText);
      receiveMessage(successText);
      try { await refresh(); } catch (_) {}
      await loadPurchasingData();
    } catch (error) {
      if (before === currentContext()) { receiveMessage(error.message || 'Approvisionnement refusé.'); toast(error.message || 'Approvisionnement refusé.'); }
    }
  }
  function groupReceiveLines(group, requirePrice) {
    const card = document.querySelector('[data-receive-product="' + group.product_id + '"]');
    const priceInput = card?.querySelector('[data-receive-price]');
    const price = Math.max(0, Math.floor(Number(priceInput?.value) || 0));
    if (requirePrice && !(price > 0) && !(Number(group.price || 0) > 0)) {
      receiveMessage('Indique le prix de vente de ' + group.name + ' avant d’approvisionner.');
      priceInput?.focus();
      return null;
    }
    return group.lines.map((line) => {
      const input = card?.querySelector('[data-receive-qty="' + line.purchase_item_id + '"]');
      const quantity = Math.max(0, Math.floor(Number(input?.value) || 0));
      return quantity > 0 ? {purchase_item_id: line.purchase_item_id, quantity, ...(price > 0 ? {sale_price: price} : {})} : null;
    }).filter(Boolean);
  }
  document.addEventListener('click', async (event) => {
    const one = event.target.closest('[data-receive-product-btn]');
    if (one) {
      const group = toReceive.find((item) => Number(item.product_id) === Number(one.dataset.receiveProductBtn));
      if (!group) return;
      const lines = groupReceiveLines(group, true);
      if (!lines) return;
      if (!lines.length) return receiveMessage('Indique au moins une quantité reçue.');
      one.disabled = true;
      await sendReceptions(lines, group.name + ' approvisionné.');
      one.disabled = false;
      return;
    }
    if (event.target.closest('#receiveAllBtn')) {
      const lines = [];
      for (const group of toReceive) {
        const part = groupReceiveLines(group, true);
        if (!part) return;
        lines.push(...part);
      }
      if (!lines.length) return receiveMessage('Rien à approvisionner.');
      await sendReceptions(lines, 'Tout est approvisionné.');
      return;
    }
    const undelivered = event.target.closest('[data-receive-undelivered]');
    if (undelivered) {
      const id = Number(undelivered.dataset.receiveUndelivered);
      const input = document.querySelector('[data-receive-qty="' + id + '"]');
      const quantity = Math.max(0, Math.floor(Number(input?.value) || 0));
      if (!quantity) return receiveMessage('Indique la quantité non livrée.');
      if (!await commercialConfirm('Marchandise non livrée', {total: 0, paid: 0, remaining: 0, channel: 'aucun', lines: [quantity + ' non livré(s) : ils ne rentreront pas en stock']})) return;
      const before = currentContext();
      try {
        await api('/pwa/purchases/undelivered', {method: 'POST', body: JSON.stringify({purchase_item_id: id, quantity})});
        if (before !== currentContext()) return;
        toast('Non livré enregistré.');
        await loadPurchasingData();
      } catch (error) { if (before === currentContext()) receiveMessage(error.message || 'Refusé.'); }
    }
  });

  // Reçu d'achat lisible (lignes, totaux, règlements) + PDF à imprimer ou enregistrer.
  const receiptStatusLabel = (status) => ({paid: 'Payé', credit: 'À crédit', partial: 'Partiellement payé', cancelled: 'Annulé'}[String(status)] || String(status || ''));
  function purchaseReceiptData(purchase, items, payments) {
    const rows = (items || []).map((item) => {
      const product = state.products.find((p) => Number(p.id) === Number(item.product_id));
      return {name: product?.name || 'Produit #' + item.product_id, unit: product?.unit || '', quantity: Number(item.quantity || 0), unit_cost: Number(item.unit_cost || 0), total: Number(item.line_total ?? item.quantity * item.unit_cost)};
    });
    return {purchase, rows, payments: payments || []};
  }
  function renderPurchaseReceipt(data) {
    const {purchase, rows, payments} = data;
    // Le reçu d'achat vit dans l'écran Achats (jamais en haut des autres écrans).
    let box = $('purchaseReceiptBox');
    if (!box) { box = document.createElement('details'); box.id = 'purchaseReceiptBox'; box.className = 'purchase-receipt-box'; ($('purchases') || $('appView')).prepend(box); }
    const cur = purchase.currency_code;
    box.replaceChildren();
    const heading = document.createElement('summary');
    heading.textContent = 'Achat reçu #' + purchase.id + ' — reçu';
    const body = document.createElement('div');
    body.className = 'purchase-receipt';
    body.innerHTML = '<p class="receipt-meta"><strong>' + esc(supplierName(purchase.supplier_id)) + '</strong><br>' +
      'Boutique ' + esc(state.merchant?.active_shop_name || state.merchant?.shop_id || '') + ' · ' + esc(purchase.created_at ? fmtSaleDate(purchase.created_at) : '') + '<br>' +
      esc(receiptStatusLabel(purchase.status)) + '</p>' +
      '<table class="receipt-lines"><thead><tr><th>Produit</th><th>Qté</th><th>Prix unit.</th><th>Total</th></tr></thead><tbody>' +
      rows.map((r) => '<tr><td>' + esc(r.name) + '</td><td>' + r.quantity + ' ×</td><td>' + esc(operationMoney(r.unit_cost, cur)) + '</td><td>' + esc(operationMoney(r.total, cur)) + '</td></tr>').join('') +
      '</tbody></table>' +
      '<p class="receipt-totals"><strong>Total ' + esc(operationMoney(purchase.total_amount, cur)) + '</strong><br>Payé ' + esc(operationMoney(purchase.paid_amount, cur)) + ' · Reste ' + esc(operationMoney(purchase.remaining_amount, cur)) + '</p>' +
      (payments.length ? '<p class="receipt-payments">' + payments.map((pay) => 'Règlement ' + esc(operationMoney(pay.amount, cur)) + ' · ' + esc(channelLabel(pay.channel)) + (pay.effective_at ? ' · ' + esc(fmtSaleDate(pay.effective_at)) : '')).join('<br>') + '</p>' : '');
    const pdf = document.createElement('button');
    pdf.type = 'button'; pdf.textContent = 'Télécharger le PDF'; pdf.className = 'receipt-pdf-btn';
    pdf.addEventListener('click', () => openPurchaseReceiptPdf(data));
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button'; closeBtn.textContent = 'Fermer le reçu'; closeBtn.className = 'ghost receipt-close-btn';
    closeBtn.addEventListener('click', () => box.remove());
    body.append(pdf, closeBtn);
    box.append(heading, body);
    box.open = true;
  }
  function openPurchaseReceiptPdf(data) {
    const {purchase, rows, payments} = data, cur = purchase.currency_code;
    const shop = state.merchant?.active_shop_name || state.merchant?.shop_name || 'Whatzabi';
    const html = '<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Reçu d’achat #' + purchase.id + '</title><style>' +
      '@page{size:A4;margin:16mm} body{font-family:Arial,Helvetica,sans-serif;color:#17302c;margin:0;font-size:11pt}' +
      '.bar{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #0f766e;padding-bottom:10px;margin-bottom:18px}' +
      '.bar h1{margin:0;font-size:20pt;color:#0f766e}.bar .shop{font-size:13pt;font-weight:700}.meta{display:grid;grid-template-columns:1fr 1fr;gap:6px 24px;margin-bottom:18px}' +
      '.meta span{color:#566a67;font-size:9pt;display:block;text-transform:uppercase;letter-spacing:.04em}' +
      'table{width:100%;border-collapse:collapse;margin-bottom:16px}th{background:#0f766e;color:#fff;text-align:left;padding:8px;font-size:10pt}' +
      'td{padding:8px;border-bottom:1px solid #dde7e4}td:nth-child(n+2),th:nth-child(n+2){text-align:right}' +
      '.totals{margin-left:auto;width:260px}.totals div{display:flex;justify-content:space-between;padding:4px 0}.totals .grand{font-size:13pt;font-weight:700;border-top:2px solid #17302c;margin-top:4px;padding-top:8px}' +
      '.pay{margin-top:18px;font-size:10pt;color:#44585a}.foot{margin-top:36px;border-top:1px solid #dde7e4;padding-top:8px;font-size:9pt;color:#566a67;text-align:center}' +
      '.actions{padding:8px 0 16px}@media print{.actions{display:none}}</style></head><body>' +
      '<div class="actions"><button onclick="window.print()">Imprimer / Enregistrer en PDF</button></div>' +
      '<div class="bar"><div><h1>Reçu d’achat</h1><div>N° ' + purchase.id + '</div></div><div class="shop">' + esc(shop) + '</div></div>' +
      '<div class="meta"><div><span>Fournisseur</span>' + esc(supplierName(purchase.supplier_id)) + '</div>' +
      '<div><span>Date</span>' + esc(purchase.created_at ? fmtSaleDate(purchase.created_at) : '') + '</div>' +
      '<div><span>Statut</span>' + esc(receiptStatusLabel(purchase.status)) + '</div>' +
      '<div><span>Échéance</span>' + esc(purchase.due_date || '—') + '</div></div>' +
      '<table><thead><tr><th>Produit</th><th>Qté</th><th>Prix unitaire</th><th>Total</th></tr></thead><tbody>' +
      rows.map((r) => '<tr><td>' + esc(r.name) + '</td><td>' + r.quantity + (r.unit ? ' ' + esc(r.unit) : '') + '</td><td>' + esc(operationMoney(r.unit_cost, cur)) + '</td><td>' + esc(operationMoney(r.total, cur)) + '</td></tr>').join('') +
      '</tbody></table><div class="totals"><div class="grand"><span>Total</span><span>' + esc(operationMoney(purchase.total_amount, cur)) + '</span></div>' +
      '<div><span>Payé</span><span>' + esc(operationMoney(purchase.paid_amount, cur)) + '</span></div>' +
      '<div><span>Reste à payer</span><span>' + esc(operationMoney(purchase.remaining_amount, cur)) + '</span></div></div>' +
      (payments.length ? '<div class="pay"><strong>Règlements</strong><br>' + payments.map((pay) => esc(operationMoney(pay.amount, cur)) + ' · ' + esc(channelLabel(pay.channel)) + (pay.effective_at ? ' · ' + esc(fmtSaleDate(pay.effective_at)) : '')).join('<br>') + '</div>' : '') +
      '<div class="foot">Document généré par Whatzabi · ' + esc(shop) + '</div></body></html>';
    showReceiptOverlay(html);
  }
  // Le reçu s'ouvre DANS l'application (plein écran) : pas de nouvelle fenêtre, donc toujours fermable.
  function showReceiptOverlay(html) {
    document.getElementById('purchaseReceiptOverlay')?.remove();
    const overlay = document.createElement('div');
    overlay.id = 'purchaseReceiptOverlay';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Reçu d’achat');
    overlay.innerHTML = '<div class="receipt-overlay-bar"><button type="button" data-receipt-close>← Fermer</button>' +
      '<button type="button" data-receipt-print>Imprimer / Enregistrer en PDF</button></div>';
    const frame = document.createElement('iframe');
    frame.title = 'Reçu d’achat';
    frame.srcdoc = html.replace(/<div class="actions">.*?<\/div>/, '');
    overlay.append(frame);
    const close = () => { overlay.remove(); document.removeEventListener('keydown', onKey); };
    const onKey = (event) => { if (event.key === 'Escape') close(); };
    overlay.querySelector('[data-receipt-close]').addEventListener('click', close);
    overlay.querySelector('[data-receipt-print]').addEventListener('click', () => {
      try { frame.contentWindow.focus(); frame.contentWindow.print(); } catch (_) { toast('Impression indisponible sur cet appareil.'); }
    });
    document.addEventListener('keydown', onKey);
    document.body.append(overlay);
  }
  async function openPurchaseReceipt(purchase) {
    const before = currentContext();
    const [items, payments] = await Promise.all([api('/pwa/purchases/' + purchase.id + '/items'), api('/pwa/purchases/' + purchase.id + '/payments')]);
    if (before !== currentContext()) return;
    renderPurchaseReceipt(purchaseReceiptData(purchase, items, payments));
    $('purchaseReceiptBox').scrollIntoView({block: 'start'});
  }

  document.addEventListener('click', async (event) => {
    const receiptButton=event.target.closest('[data-purchase-receipt]');
    if(receiptButton){
      const before=currentContext(),id=Number(receiptButton.dataset.purchaseReceipt),purchase=purchases.find(p=>p.id===id);
      if(!purchase)return;
      try{await openPurchaseReceipt(purchase);
      }catch(e){if(before===currentContext())toast('Reçu indisponible : '+e.message);}return;
    }
    const edit = event.target.closest('[data-purchase-edit]');
    if (edit) {
      if (hasPendingPurchase()) return purchaseMessage('Reprends d’abord l’achat en attente.');
      const line = purchaseCart.get(Number(edit.dataset.purchaseEdit));
      if (!line) return;
      purchaseCart.delete(line.product.id);
      renderPurchaseCart();
      $('purchaseProductEditor').hidden = false;
      $('purchaseOpenProductsBtn')?.setAttribute('aria-expanded', 'true');
      $('purchaseProductSearch').value = '';
      syncPurchaseSelectors();
      $('purchaseProduct').value = String(line.product.id);
      if ($('purchaseUnit')) $('purchaseUnit').textContent = line.product.unit || 'unité';
      $('purchaseQty').value = String(line.quantity);
      $('purchaseUnitCost').value = String(line.unit_cost);
      saveDraft();
      purchaseMessage('Modifie la quantité ou le prix, puis ajoute de nouveau le produit.');
      $('purchaseQty').focus();
      return;
    }
    const suggest = event.target.closest('[data-purchase-suggest]');
    if (suggest) {
      const line = purchaseCart.get(Number(suggest.dataset.purchaseSuggest));
      if (line) { line.sale_price = suggestSalePrice(line.unit_cost); saveDraft(); renderPurchaseCart(); refreshPurchaseSubmit(); }
      return;
    }
    const remove = event.target.closest('[data-purchase-remove]');
    if (remove) {
      if (hasPendingPurchase()) return purchaseMessage('Reprends d’abord l’achat en attente.');
      purchaseCart.delete(Number(remove.dataset.purchaseRemove));
      renderPurchaseCart();
      saveDraft();
      return;
    }

    const due = event.target.closest('[data-purchase-due-days]');
    if (due) {
      if (hasPendingPurchase()) return;
      setPurchaseDueDays(due.dataset.purchaseDueDays);
      refreshPurchaseSubmit();
      saveDraft();
      return;
    }

    const debt = event.target.closest('[data-supplier-debt]');
    if (debt) {
      openSupplierDebtPayment(Number(debt.dataset.supplierDebt));
      return;
    }

    const pay = event.target.closest('[data-supplier-pay]');
    if (pay) {
      openSupplierPayment(Number(pay.dataset.supplierPay));
    }
  });

  let submittingPurchase = false;
  const purchaseStorageKey = () => {
    if (!token || !state.merchant?.id || !state.merchant?.shop_id) throw new Error('Choisis une boutique.');
    return 'whatzabi:purchase:v2:' + state.merchant.id + ':' + state.merchant.shop_id;
  };
  function readPendingPurchase(key) {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const pending = JSON.parse(raw);
    if (!pending.key || !pending.payload) throw new Error('Achat en attente illisible. Contacte le support avant de recommencer.');
    return pending;
  }
  function hasPendingPurchase() {
    try { return Boolean(readPendingPurchase(purchaseStorageKey())); }
    catch (_) { return true; }
  }
  function validatePurchaseReceipt(receipt, payload) {
    // PurchaseRead has no echoed key, tenant or items. The scoped server journal
    // binds this POST's immutable key/payload to its receipt; verify all available
    // business fields, never infer a match by looking for a similar purchase.
    const total = payload.items.reduce((sum, line) => sum + (line.line_total ?? line.quantity * line.unit_cost), 0);
    const paid = payload.paid_amount ?? 0;
    const remaining = total - paid;
    const status = remaining === 0 ? 'paid' : paid === 0 ? 'credit' : 'partial';
    const sameRate = payload.exchange_rate == null
      ? receipt?.exchange_rate === null
      : receipt?.exchange_rate != null && Number.isFinite(Number(receipt.exchange_rate)) &&
        Number(receipt.exchange_rate) === Number(payload.exchange_rate);
    if (!receipt || Array.isArray(receipt) || typeof receipt !== 'object' ||
        !Number.isSafeInteger(receipt.id) || receipt.id <= 0 ||
        ![total, paid, remaining, receipt.total_amount, receipt.paid_amount, receipt.remaining_amount].every(Number.isSafeInteger) ||
        receipt.supplier_id !== (payload.supplier_id ?? null) ||
        receipt.total_amount !== total || receipt.paid_amount !== paid ||
        receipt.remaining_amount !== remaining || receipt.status !== status ||
        receipt.original_amount !== (payload.original_amount ?? total) ||
        receipt.original_currency !== (payload.original_currency || 'XOF').toUpperCase() ||
        receipt.due_date !== (payload.due_date ?? null) || !sameRate ||
        typeof receipt.created_at !== 'string' || !Number.isFinite(Date.parse(receipt.created_at))) {
      const error = new Error('Confirmation incertaine : reçu incomplet ou incohérent.');
      error.confirmationUncertain = true;
      throw error;
    }
    return receipt;
  }
  function renderPendingPurchase() {
    const button = $('purchaseRetryBtn');
    if (!button) return;
    let pending = false;
    try { pending = Boolean(readPendingPurchase(purchaseStorageKey())); button.hidden = !pending; }
    catch (_) { button.hidden = true; }
    button.disabled = submittingPurchase || draftBlocked || !can('purchase.create');
    refreshPurchaseSubmit();
    if ($('purchaseSubmitBtn')) $('purchaseSubmitBtn').hidden = pending;
    for (const id of [...draftFields, 'purchaseSupplier', 'purchaseAddLineBtn', 'purchaseCreateSupplierBtn', 'purchaseProduct', 'purchaseOpenProductsBtn', 'purchaseCreateProductBtn', 'purchaseScanBtn']) {
      if ($(id)) $(id).disabled = pending || !can('purchase.create') || (id === 'purchaseSupplier' && (supplierLoadState !== 'ready' || !can('supplier.read')));
    }

  }
  async function sendPurchase(payload = null) {
    if (submittingPurchase || !can('purchase.create') || draftBlocked) return;
    submittingPurchase = true;
    const button = $('purchaseSubmitBtn');
    button.disabled = true;
    const before = currentContext();
    let operationKey = null, operationRaw = null, confirmedId = null;
    try {
      const storageKey = purchaseStorageKey();
      operationKey = storageKey;
      const submit = async () => {
        if (before !== currentContext()) throw new Error('La boutique a changé. Reprends l’achat dans sa boutique.');
        let pending = readPendingPurchase(storageKey);
        if (pending && payload && JSON.stringify(pending.payload) !== JSON.stringify(payload)) {
          throw new Error('Un achat attend confirmation. Utilise « Reprendre l’achat en attente » avant de créer un autre achat.');
        }
        if (!pending) {
          if (!payload) return;
          pending = {key: crypto.randomUUID(), payload, origin: {
            merchant_id: state.merchant.id, shop_id: state.merchant.shop_id, user_id: state.merchant.user_id
          }};
          // Fail closed if browser storage is unavailable. Never send an
          // operation whose identity cannot survive a lost response/reload.
          const serialized = JSON.stringify(pending);
          localStorage.setItem(storageKey, serialized);
          if (localStorage.getItem(storageKey) !== serialized) throw new Error('Conservation locale non vérifiée. Aucun achat envoyé.');
        }
        operationRaw = localStorage.getItem(storageKey);
        if (!operationRaw || JSON.stringify(JSON.parse(operationRaw)) !== JSON.stringify(pending)) {
          throw new Error('L’achat en attente a changé. Vérifie les autres onglets avant de reprendre.');
        }
        const originalDraftKey = draftKey();
        const originalDraft = localStorage.getItem(originalDraftKey);
        if (pending.origin && (Number(pending.origin.merchant_id) !== Number(state.merchant.id) ||
            Number(pending.origin.shop_id) !== Number(state.merchant.shop_id) ||
            Number(pending.origin.user_id || 0) !== Number(state.merchant.user_id || 0))) {
          throw sessionFailure('Cet achat appartient à un autre compte ou une autre boutique. Il est conservé.', 403);
        }
        renderPendingPurchase();
        const receipt = validatePurchaseReceipt(await api('/pwa/purchases', {
            method: 'POST',
            requireJsonResponse: true,
            body: JSON.stringify({...pending.payload, idempotency_key: pending.key}),
          }), pending.payload);
        confirmedId = receipt.id;
        // A late body belongs only to the context and operation that sent it.
        // Keep the original pending entry if the session expired or changed.
        if (before !== currentContext()) return;
        if (!sessionIsUnexpired()) {
          logout('Session expirée. Reconnecte-toi pour retrouver la confirmation de cet achat.');
          return;
        }
        if (localStorage.getItem(storageKey) !== operationRaw) {
          purchaseMessage('Achat #' + receipt.id + ' confirmé. Une autre opération locale est conservée ; vérifie les autres onglets.');
          return;
        }
        // Serialized under the existing Web Lock; never erase another tab's draft.
        const unchangedDraft = localStorage.getItem(originalDraftKey) === originalDraft;
        if (unchangedDraft && originalDraft !== null) localStorage.removeItem(originalDraftKey);
        localStorage.removeItem(storageKey);
        if (unchangedDraft) {
          purchaseCart.clear();
          $('purchasePaymentMode').value = 'paid';
          $('purchasePaidAmount').value = '0';
          $('purchaseDueDate').value = '';
          resetPurchaseDate();
          renderPurchaseCart();
        } else {
          purchaseCart.clear();
          restoreDraft();
          renderPurchaseCart();
        }
        purchaseMessage('Achat #' + receipt.id + ' enregistré. Stock mis à jour.');
        toast('Achat #' + receipt.id + ' enregistré. Stock mis à jour.');
        try { await openPurchaseReceipt(receipt); }
        catch (_) { commercialReceipt('Achat reçu', {...receipt,channel:pending.payload.paid_amount>0?pending.payload.payment_channel:'aucun'}); }
        try { await refresh(); await loadPurchasingData(); }
        catch (_) { toast('Achat enregistré. Actualise pour voir les nouveaux totaux.'); }
      };
      // The browser lock also serializes two tabs sharing this shop outbox.
      if (globalThis.navigator?.locks) {
        await navigator.locks.request(storageKey, {ifAvailable: true}, async lock => {
          if (!lock) throw new Error('Un achat est déjà en cours dans un autre onglet.');
          await submit();
        });
      } else {
        throw new Error('Mets à jour ton navigateur pour enregistrer les achats en sécurité.');
      }
    } catch (error) {
      if (before !== currentContext()) return;
      let retained = false;
      try { retained = Boolean(operationRaw && localStorage.getItem(operationKey) === operationRaw); } catch (_) {}
      const message = confirmedId
        ? 'Achat #' + confirmedId + ' confirmé. Nettoyage local non terminé : ne crée pas un nouvel achat ; fais vérifier la reprise.'
        : retained
          ? (error.status ? businessError(error) : 'Confirmation incertaine. L’achat et sa clé sont conservés. Reprends le même achat pour obtenir son reçu.')
          : 'Conservation de l’achat non vérifiable. Ne ressaisis pas : conserve les informations affichées et demande un rapprochement en lecture seule.';
      purchaseMessage(message);
      if (retained && [400,422].includes(error.status)) {
        let correct = $('purchaseCorrectRefused');
        if (!correct) { correct=document.createElement('button');correct.id='purchaseCorrectRefused';correct.type='button';$('purchaseRetryBtn').after(correct); }
        correct.hidden=false;correct.textContent='Corriger l’achat refusé sans écriture';
        correct.onclick=()=>{ if(before===currentContext() && localStorage.getItem(operationKey)===operationRaw) {localStorage.setItem(operationKey+':refused:'+JSON.parse(operationRaw).key,operationRaw);localStorage.removeItem(operationKey);correct.hidden=true;renderPendingPurchase();purchaseMessage('Corrige puis confirme un nouvel envoi.');}};
      }
      toast(message);
    } finally {
      submittingPurchase = false;
      button.disabled = false;
      renderPendingPurchase();
    }
  }
  $('purchaseRetryBtn')?.addEventListener('click', () => sendPurchase());

  $('purchaseSubmitBtn')?.addEventListener('click', async () => {
    if (submittingPurchase) return;
    if (!can('purchase.create')) return toast('Permission insuffisante.');
    if (!purchaseCart.size) return purchaseMessage('Ajoute au moins un produit.');
    if (draftBlocked || hasPendingPurchase()) return purchaseMessage('Reprends d’abord l’achat en attente ou résous le problème de stockage.');

    const supplierId = Number($('purchaseSupplier').value) || null;

    const total = purchaseTotal();
    const paidAmount = Number($('purchasePaidAmount').value || 0);
    if (!Number.isSafeInteger(paidAmount) || paidAmount < 0 || paidAmount > total) {
      return purchaseMessage('Le montant payé doit être entier, entre zéro et le total de l’achat.');
    }

    const remaining = total - paidAmount;
    if (remaining > 0 && !supplierId) {
      purchaseMessage('Choisis ou crée un fournisseur pour le montant restant à payer.');
      $('purchaseSupplier').focus();
      return;
    }
    const dueDate = $('purchaseDueDate').value || null;
    if (remaining > 0 && !dueDate) {
      purchaseMessage('Il reste ' + money(remaining) + ' à payer. Choisis une échéance pour la dette fournisseur.');
      $('purchaseDueDate').setAttribute('aria-invalid', 'true');
      $('purchaseDueDate').focus();
      return;
    }
    purchaseMessage('');
    $('purchaseDueDate').removeAttribute('aria-invalid');
    const occurredAt = purchaseOccurredAt();
    if (occurredAt && Date.parse(occurredAt) > Date.now() + 5 * 60 * 1000) return purchaseMessage('La date d’achat ne peut pas être dans le futur.');
    // Achat d'un autre jour : le paiement initial prend la date de l'achat (serveur).
    const paymentEffectiveAt=paidAmount>0 && !occurredAt?new Date().toISOString():null;
    const paymentReference = paidAmount > 0 && !$('purchasePaymentReferenceField')?.hidden ? ($('purchasePaymentReference')?.value || '').trim() : '';
    if (!await commercialConfirm('Confirmer l’achat reçu', {date:occurredAt || paymentEffectiveAt,total, paid:paidAmount, remaining, channel:paidAmount > 0 ? ($('purchasePaymentChannel').selectedOptions[0]?.textContent || $('purchasePaymentChannel').value) + (paymentReference ? ' · réf. ' + paymentReference : '') : 'aucun', lines:[...purchaseCart.values()].map(l=>l.quantity+' × '+l.product.name+' · '+money(l.unit_cost))})) return;

    if (!isLater()) await applySalePrices();
    await sendPurchase({
          ...(isLater() ? {reception: 'separate'} : {}),
          supplier_id: supplierId,
          items: [...purchaseCart.values()].map((line) => ({
            product_id: line.product.id,
            quantity: line.quantity,
            unit_cost: line.unit_cost,
          })),
          paid_amount: paidAmount,
          payment_effective_at: paymentEffectiveAt,
          payment_channel: $('purchasePaymentChannel').value,
          ...(paymentReference ? { payment_reference: paymentReference } : {}),
          due_date: remaining > 0 ? dueDate : null,
          ...(occurredAt ? { occurred_at: occurredAt } : {}),
          original_amount: total,
          original_currency: state.currencyContext?.shop_currency || 'XOF',
          exchange_rate: null,
    });
  });

  function openSupplierDebtPayment(supplierId) {
    const supplier = suppliers.find(
      (item) => Number(item.id) === Number(supplierId)
    );
    const openPurchases = purchases
      .filter((purchase) =>
        Number(purchase.supplier_id) === Number(supplierId) &&
        Number(purchase.remaining_amount || 0) > 0 &&
        String(purchase.status) !== 'cancelled'
      )
      .sort((a, b) => {
        const dueA = a.due_date || '9999-12-31';
        const dueB = b.due_date || '9999-12-31';
        if (dueA !== dueB) return dueA.localeCompare(dueB);
        return Number(a.id) - Number(b.id);
      });

    if (!openPurchases.length) {
      toast('Aucune dette ouverte pour ce fournisseur.');
      return;
    }

    showTab('purchases');
    openSupplierPayment(openPurchases[0].id);

    if (openPurchases.length > 1) {
      toast(
        (supplier?.name || 'Fournisseur') +
        ' a ' + openPurchases.length +
        ' achats non soldés. Le paiement commence par le plus ancien.'
      );
    }
  }

  function openSupplierPayment(purchaseId) {
    const purchase = purchases.find((item) => Number(item.id) === Number(purchaseId));
    if (!purchase) return toast('Achat introuvable.');

    selectedPayablePurchaseId = purchase.id;
    $('supplierPaymentTitle').textContent = 'Paiement · ' + supplierName(purchase.supplier_id);
    $('supplierPaymentMeta').textContent =
      'Achat #' + purchase.id + ' · reste ' + operationMoney(purchase.remaining_amount,purchase.currency_code) +
      ' · échéance ' + fmtDueDate(purchase.due_date) +
      ' · paiement partiel possible';
    $('supplierPaymentAmount').value = String(purchase.remaining_amount);
    $('supplierPaymentAmount').max = String(purchase.remaining_amount);
    $('supplierPaymentReference').value = '';
    $('supplierPaymentSheet').hidden = false;
    PaymentJournal.open('supplier', purchase.id);
  }

  function closeSupplierPayment() {
    $('supplierPaymentSheet').hidden = true;
    selectedPayablePurchaseId = null;
  }

  $('supplierPaymentCloseBtn')?.addEventListener('click', closeSupplierPayment);

  $('supplierPaymentSubmitBtn')?.addEventListener('click', async () => {
    const purchase = purchases.find(
      (item) => Number(item.id) === Number(selectedPayablePurchaseId)
    );
    if (!purchase) return toast('Achat introuvable.');

    const amount = Number($('supplierPaymentAmount').value);
    if (!Number.isFinite(amount) || amount <= 0) return toast('Montant invalide.');


    const button = $('supplierPaymentSubmitBtn');
    button.disabled = true;
    try {
      const confirmed = await PaymentJournal.send('supplier', {purchase_id:purchase.id,supplier_id:purchase.supplier_id,amount,
        channel:$('supplierPaymentChannel').value,reference:$('supplierPaymentReference').value.trim() || null});
      if (!confirmed) return;

      closeSupplierPayment();
      await loadPurchasingData();
      toast(
        amount === Number(purchase.remaining_amount || 0)
          ? 'Dette fournisseur soldée.'
          : 'Paiement fournisseur enregistré.'
      );
    } catch (error) {
      PaymentJournal.open('supplier', purchase.id);
      toast(error.message || 'Impossible d’enregistrer le paiement.');
    } finally {
      button.disabled = false;
    }
  });

  const originalRender = render;
  render = function() {
    if (supplierContext !== currentContext()) {
      supplierContext = currentContext();
      purchaseCart.clear();
      purchases = [];
      restoredSupplier = '';
      restoredProduct = '';
      catalogRequest++;
      $('purchaseSupplier').value = '';
      $('purchasePaymentMode').value = 'paid';
      $('purchasePaymentChannel').value = 'cash';
      if ($('purchasePaymentReference')) $('purchasePaymentReference').value = '';
      $('purchaseProductSearch').value = '';
      $('purchaseQty').value = '1';
      $('purchaseUnitCost').value = '0';
      $('purchaseUnit').textContent = 'unité';
      $('purchaseCatalogStatus').textContent = '';
      $('purchaseProductEditor').hidden = true;
      $('purchaseOpenProductsBtn').setAttribute('aria-expanded', 'false');
      $('purchaseNewProduct').hidden = true;
      $('purchaseNewProductName').value = '';
      $('purchaseNewProductUnit').value = 'unité';
      $('purchaseNewProductCost').value = '0';
      $('purchaseNewProductStatus').textContent = '';
      $('supplierName').value = '';
      $('supplierPhone').value = '';
      if ($('purchasePaidAmount')) $('purchasePaidAmount').value = '0';
      if ($('purchaseDueDate')) $('purchaseDueDate').value = '';
      suppliers = [];
      supplierLoadState = 'idle';
      loadedShopId = null;
      loadingPurchasingData = false;
      supplierLoadId++;
      resetSupplierGuide();
      purchaseMessage('');
      restoreDraft();
    }
    originalRender();
    PaymentJournal.render();
    syncPurchaseSelectors();
    syncPurchaseDetailsVisibility();
    renderSupplierWorkspace();
    renderSupplierDebtDashboard();
    renderPurchases();
    renderPurchaseCart();
    renderPendingPurchase();
    if(state.finance)renderFinanceOverview(state.finance);

    const currentShopId = state.merchant?.shop_id ?? null;
    if (
      token &&
      state.merchant &&
      currentShopId !== loadedShopId &&
      !loadingPurchasingData
    ) {
      loadPurchasingData();
    }
  };

  document.addEventListener('click', (event) => {
    const tab = event.target.closest('[data-open-tab]');
    if (tab && tab.dataset.openTab !== 'suppliers') resetSupplierGuide();
    if (tab && (tab.dataset.openTab === 'suppliers' || tab.dataset.openTab === 'purchases')) {
      loadPurchasingData();
    }
  });

  $('purchaseDueDate')?.addEventListener('input', () => {
    refreshPurchaseSubmit();
    purchaseMessage('');
    $('purchaseDueDate').removeAttribute('aria-invalid');
  });

  $('purchaseOpenProductsBtn')?.addEventListener('click', () => {
    if (!can('purchase.create')) return;
    $('purchaseProductEditor').hidden = false;
    $('purchaseOpenProductsBtn').setAttribute('aria-expanded', 'true');
    $('purchaseProductSearch').focus();
    void loadPurchaseProducts();
  });
  // Scanner à l'achat : retrouve le produit par son code-barres, sinon propose de le créer (code mémorisé).
  let pendingPurchaseBarcode = '';
  const purchaseScanMessage = (text) => { if ($('purchaseScanStatus')) $('purchaseScanStatus').textContent = text; };
  const openPurchaseEditor = async () => {
    $('purchaseProductEditor').hidden = false;
    $('purchaseOpenProductsBtn').setAttribute('aria-expanded', 'true');
    await loadPurchaseProducts();
  };
  $('purchaseScanBtn')?.addEventListener('click', () => {
    if (!can('purchase.create')) return;
    if (typeof window.whatzabiOpenPurchaseScan !== 'function') return purchaseScanMessage('Scanner indisponible sur cet appareil.');
    pendingPurchaseBarcode = '';
    purchaseScanMessage('');
    window.whatzabiOpenPurchaseScan();
  });
  const sameProductName = (value) => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
  // Produit reconnu en photo mais absent du catalogue : on pré-remplit la création (rien n'est créé sans validation).
  window.whatzabiPurchaseNewProduct = async (candidate, code) => {
    await openPurchaseEditor();
    pendingPurchaseBarcode = code || '';
    if (!can('product.create')) return purchaseScanMessage('« ' + (candidate?.name || 'Produit') + ' » est absent du catalogue. Ton rôle ne permet pas de le créer : demande à un responsable.');
    $('purchaseNewProduct').hidden = false;
    $('purchaseNewProductName').value = candidate?.name || '';
    $('purchaseNewProductUnit').value = candidate?.unit || 'unité';
    if (candidate?.purchase_price) $('purchaseNewProductCost').value = String(Math.round(candidate.purchase_price));
    purchaseScanMessage('Produit non trouvé au catalogue : vérifie la fiche puis enregistre-la.');
    $('purchaseNewProductName').focus();
  };
  // Facture scannée : chaque ligne rejoint l'achat ; les produits inconnus sont créés (stock 0) si le rôle le permet.
  window.whatzabiPurchaseAddScanned = async (items) => {
    if (!can('purchase.create')) return;
    if (hasPendingPurchase()) return purchaseScanMessage('Reprends d’abord l’achat en attente.');
    const before = currentContext();
    await openPurchaseEditor();
    let added = 0, created = 0, skipped = 0, noPrice = 0;
    for (const item of items || []) {
      let product = item.product_id ? state.products.find((p) => Number(p.id) === Number(item.product_id)) : null;
      if (!product) product = state.products.find((p) => sameProductName(p.name) === sameProductName(item.name));
      const cost = Math.round(Number(item.unit_cost) || 0);
      if (!product) {
        if (!can('product.create') || !item.name) { skipped++; continue; }
        try {
          let categoryId = null;
          try { categoryId = await window.whatzabiCategories?.ensure(item.category); } catch {}
          const body = {name:item.name, unit:item.unit || 'unité', stock:0, purchase_price:Math.max(0, cost), price:0, threshold:0};
          if (categoryId) body.category_id = categoryId;
          product = await api('/pwa/products', {method:'POST', body:JSON.stringify(body)});
          if (before !== currentContext()) return;
          state.products.push(product);
          created++;
        } catch (error) { skipped++; continue; }
      }
      const quantity = Math.max(1, Math.floor(Number(item.quantity) || 1));
      const previous = purchaseCart.get(product.id);
      const unitCost = cost > 0 ? cost : (previous?.unit_cost || Number(product.purchase_price) || 0);
      if (unitCost <= 0) noPrice++;
      purchaseCart.set(product.id, {product, quantity: quantity + (previous?.quantity || 0), unit_cost: unitCost});
      added++;
    }
    syncPurchaseSelectors();
    renderPurchaseCart();
    saveDraft();
    let text = added + ' ligne' + (added > 1 ? 's' : '') + ' ajoutée' + (added > 1 ? 's' : '') + ' à l’achat';
    if (created) text += ' dont ' + created + ' nouveau' + (created > 1 ? 'x' : '') + ' produit' + (created > 1 ? 's' : '');
    if (skipped) text += ' · ' + skipped + ' ignorée' + (skipped > 1 ? 's' : '') + ' (produit absent du catalogue)';
    if (noPrice) text += ' · ' + noPrice + ' sans prix d’achat : touche la ligne pour le saisir';
    purchaseScanMessage(text + '.');
  };
  window.whatzabiPurchaseSelectProduct = async (productId) => {
    await openPurchaseEditor();
    const product = state.products.find((item) => Number(item.id) === Number(productId));
    if (!product) return purchaseScanMessage('Produit trouvé mais absent de la liste : actualise les produits.');
    $('purchaseProductSearch').value = '';
    syncPurchaseSelectors();
    $('purchaseProduct').value = String(product.id);
    $('purchaseUnit').textContent = product.unit;
    $('purchaseUnitCost').value = String(product.purchase_price || 0);
    purchaseScanMessage('Produit scanné : ' + product.name + '. Indique la quantité puis ajoute-le à l’achat.');
    saveDraft();
    $('purchaseQty').focus();
  };
  // Depuis « Stock intelligent » : ouvre un achat avec le produit et la quantité conseillée.
  window.whatzabiPurchasePrefill = async (productId, quantity) => {
    if (!can('purchase.create')) return;
    showTab('purchases');
    await window.whatzabiPurchaseSelectProduct(productId);
    const qty = Math.max(1, Math.floor(Number(quantity) || 1));
    if ($('purchaseQty')) $('purchaseQty').value = String(qty);
    saveDraft();
  };
  window.whatzabiPurchaseUnknownBarcode = async (code) => {
    await openPurchaseEditor();
    pendingPurchaseBarcode = code;
    if (!can('product.create')) return purchaseScanMessage('Code ' + code + ' inconnu. Ton rôle ne permet pas de créer le produit : demande à un responsable.');
    $('purchaseNewProduct').hidden = false;
    $('purchaseNewProductName').value = '';
    $('purchaseNewProductUnit').value = 'unité';
    purchaseScanMessage('Code ' + code + ' inconnu : crée le produit, le code lui sera associé.');
    $('purchaseNewProductName').focus();
  };
  $('purchaseRefreshProductsBtn')?.addEventListener('click', loadPurchaseProducts);
  $('purchaseProductSearch')?.addEventListener('input', () => { syncPurchaseSelectors(); saveDraft(); });
  $('purchaseCreateProductBtn')?.addEventListener('click', () => {
    if (!can('product.create')) return;
    $('purchaseNewProduct').hidden = false;
    $('purchaseNewProductName').value = $('purchaseProductSearch').value.trim();
    $('purchaseNewProductUnit').value = $('purchaseUnit').textContent || 'unité';
    $('purchaseNewProductCost').value = $('purchaseUnitCost').value;
    saveDraft();
    $('purchaseNewProductName').focus();
  });
  $('purchaseCancelProductBtn')?.addEventListener('click', () => { if (!creatingProduct) { $('purchaseNewProduct').hidden = true; saveDraft(); $('purchaseCreateProductBtn').focus(); } });
  $('purchaseSaveProductBtn')?.addEventListener('click', async () => {
    if (creatingProduct || !can('product.create')) return;
    const name = $('purchaseNewProductName').value.trim(), unit = $('purchaseNewProductUnit').value.trim();
    if (!name || !unit) { $('purchaseNewProductStatus').textContent = 'Renseigne le nom et l’unité du produit.'; return; }
    const cost = Number($('purchaseNewProductCost').value);
    if (!Number.isSafeInteger(cost) || cost < 0) { $('purchaseNewProductStatus').textContent = 'Saisis un prix d’achat entier, positif ou nul.'; return; }
    const price = Number($('purchaseNewProductPrice')?.value || 0);
    if (!Number.isSafeInteger(price) || price < 0) { $('purchaseNewProductStatus').textContent = 'Saisis un prix de vente entier, positif ou nul.'; return; }
    // Produit déjà au catalogue sous ce nom : on le sélectionne au lieu de créer un doublon.
    const sameName = (value) => String(value || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
    const existingProduct = state.products.find((item) => sameName(item.name) === sameName(name));
    if (existingProduct) {
      $('purchaseProductSearch').value = '';
      syncPurchaseSelectors();
      $('purchaseProduct').value = String(existingProduct.id);
      $('purchaseUnit').textContent = existingProduct.unit;
      $('purchaseUnitCost').value = String(existingProduct.purchase_price || cost);
      $('purchaseNewProduct').hidden = true;
      $('purchaseNewProductStatus').textContent = '';
      $('purchaseCatalogStatus').textContent = 'Produit déjà au catalogue, sélectionné : ' + existingProduct.name + '. Ajoute-le à l’achat.';
      saveDraft();
      return $('purchaseQty').focus();
    }
    const before = currentContext();
    creatingProduct = true;
    $('purchaseSaveProductBtn').disabled = true;
    try {
      const product = await api('/pwa/products', {method:'POST', body:JSON.stringify({name, unit, stock:0, purchase_price:cost, price, threshold:0})});
      if (before !== currentContext()) return;
      state.products.push(product);
      if (pendingPurchaseBarcode && can('product.barcode')) {
        try {
          await api('/pwa/catalog/barcode/' + encodeURIComponent(pendingPurchaseBarcode) + '/associate', {method:'POST', body:JSON.stringify({product_id: product.id})});
          purchaseScanMessage('Code-barres ' + pendingPurchaseBarcode + ' associé à ' + product.name + '.');
        } catch (error) {
          purchaseScanMessage('Produit créé, mais le code-barres n’a pas pu être associé : fais-le depuis le catalogue.');
        }
      }
      pendingPurchaseBarcode = '';
      $('purchaseProductSearch').value = '';
      syncPurchaseSelectors();
      $('purchaseProduct').value = String(product.id);
      $('purchaseUnit').textContent = product.unit;
      $('purchaseUnitCost').value = String(product.purchase_price || 0);
      $('purchaseNewProduct').hidden = true;
      $('purchaseNewProductStatus').textContent = '';
      $('purchaseCatalogStatus').textContent = 'Produit créé (coût ' + money(cost) + (price ? ', prix de vente ' + money(price) : ', prix de vente à compléter dans le catalogue') + '). Indique la quantité puis ajoute-le à l’achat.';
      $('purchaseQty').focus();
      saveDraft();
    } catch (error) {
      if (before !== currentContext()) return;
      $('purchaseNewProductStatus').textContent = error.status ? businessError(error) : 'Création non confirmée. Actualise les produits et recherche ce nom avant de le recréer.';
    } finally { creatingProduct = false; $('purchaseSaveProductBtn').disabled = false; }
  });
  for (const id of draftFields) $(id)?.addEventListener('input', () => { updatePayment(); saveDraft(); });
  $('purchasePaymentMode')?.addEventListener('change', () => { updatePayment(); saveDraft(); });
  $('purchasePaymentChannel')?.addEventListener('change', () => { updatePayment(); saveDraft(); });

  supplierContext = currentContext();
  restoreDraft();
  syncPurchaseSelectors();
  renderPurchaseCart();
  renderPendingPurchase();
  syncPurchaseDetailsVisibility();
  loadPurchasingData();
})();
