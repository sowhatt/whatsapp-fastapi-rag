(() => {
  const cart = new Map();
  let cartScope = '';
  let draftId=null;
  const sent=()=>cartScope && localStorage.getItem('whatzabi:express-sent:v1:'+cartScope);
  const draftKey = scope => 'whatzabi:express-draft:v2:' + scope;
  const activeScope = () => state.merchant?.id && state.merchant?.shop_id
    ? `${state.merchant.id}:${state.merchant.user_id}:${state.merchant.shop_id}` : '';
  const checkoutFields=['expressCustomer','expressChannel','expressDepositChannel','expressPaymentReference','expressDueDate','expressPaidAmount','expressTendered'];
  let restoredCustomer='';
  function persistDraft() {
    if (!cartScope) return;
    try {
      if(cart.size && !draftId)draftId=crypto.randomUUID();
      if (cart.size) localStorage.setItem(draftKey(cartScope), JSON.stringify({draftId,lines:[...cart.values()],fields:Object.fromEntries(checkoutFields.map(id=>[id,$(id)?.value || ''])),step:expressStep}));
      else localStorage.removeItem(draftKey(cartScope));
    } catch { toast('Stockage du brouillon indisponible. Gardez cette page ouverte.'); }
  }
  function syncDraftScope() {
    const next = activeScope();
    if (next !== cartScope) {
      persistDraft();
      cart.clear(); cartScope = next; expressStep = 'products'; query = '';
      try {
        const draft = next ? JSON.parse(localStorage.getItem(draftKey(next)) || 'null') : null;
        for(const id of checkoutFields) if($(id)) $(id).value=draft?.fields?.[id] ?? ({expressChannel:'cash',expressDepositChannel:'cash',expressPaidAmount:'0'}[id] || '');
        draftId=draft?.draftId || null;
        restoredCustomer=draft?.fields?.expressCustomer || '';
        expressStep=draft?.step || 'products';
        for (const row of draft?.lines || []) if (row?.product?.id && Number(row.quantity) > 0) cart.set(row.product.id, row);
      } catch { toast('Brouillon illisible : les données conservées demandent une vérification.'); }
    }
    for (const line of cart.values()) {
      const product = state.products?.find(p => p.id === line.product.id);
      if (product) line.product = product;
    }
  }
  function finishDraft(scope) {
    if (cartScope === scope) {cart.clear();draftId=null;}
    try { localStorage.removeItem(draftKey(scope)); } catch {}
  }

  let editingPriceId = null;
  const approvedQty = new Map();
  let priceRequestTimer = null;
  let query = '';
  let frequentProductIds = [];
  let showAllFrequentProducts = false;
  let expressStep = 'products';
  let activeCategory = 'all';

  // Le sac et le kilo partagent le même stock : on compte tout le panier ensemble.
  const cartLevels = (except = null) => stockLevelsAfter(
    [...cart.values()].filter((l) => l.product.id !== except).map((l) => [l.product.id, l.quantity]));
  const availableFor = (product) => sellableStock(product, cartLevels(product.id));

  const money = (n) => fmt(Number(n || 0));
  const total = () => [...cart.values()].reduce((sum, line) => sum + Number(line.unitPrice ?? line.product.price ?? 0) * line.quantity, 0);

  function isCreditMode() {
    const channel = $('expressChannel')?.value;
    return channel === 'credit' || channel === 'partial';
  }

  function setDueDateDays(days) {
    const input = $('expressDueDate');
    if (!input) return;
    const date = new Date();
    date.setDate(date.getDate() + Number(days || 0));
    const yyyy = date.getFullYear();
    const mm = String(date.getMonth() + 1).padStart(2, '0');
    const dd = String(date.getDate()).padStart(2, '0');
    input.value = yyyy + '-' + mm + '-' + dd;
  }

  function syncCreditFields() {
    const credit = isCreditMode();
    const wrap = $('expressCreditFields');
    const due = $('expressDueDate');
    const customer = $('expressCustomer');
    if (wrap) wrap.hidden = !credit;
    const mode=$('expressChannel')?.value;
    const paid=mode==='credit'?0:mode==='partial'?Number($('expressPaidAmount').value):total();
    $('expressDepositField').hidden=paid<=0;
    $('expressPaidField').hidden=mode!=='partial';
    $('expressTenderedField').hidden=mode!=='cash' || $('expressDepositChannel').value!=='cash';
    const tendered=$('expressTendered').value===''?paid:Number($('expressTendered').value);
    $('expressAmounts').textContent='Total '+money(total())+' · Payé '+money(paid)+' · Reste '+money(total()-paid)+(!$('expressTenderedField').hidden?' · Rendu '+money(Math.max(0,tendered-paid)):'');
    $('expressNewCustomer').hidden=!can('customer.create');
    if (due) due.required = credit;
    if (customer) customer.required = credit;
    if (due) due.min = localToday();
    if (credit && due && !due.value) setDueDateDays(30);
    if ($('expressPaymentReferenceField')) $('expressPaymentReferenceField').hidden = paid <= 0 || $('expressDepositChannel').value !== 'mobile_money';
    renderCustomerInfo();
  }

  function localToday() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }

  // Situation du client choisi : dette en cours et créances en retard, pour décider d'un crédit.
  function renderCustomerInfo() {
    const box = $('expressCustomerInfo');
    if (!box) return;
    const id = Number($('expressCustomer')?.value || 0);
    const customer = id ? (state.customers || []).find((c) => Number(c.id) === id) : null;
    if (!customer) { box.hidden = true; box.textContent = ''; box.classList.remove('error'); return; }
    if (state.offline) {
      box.hidden = false; box.classList.remove('error');
      box.textContent = 'Dette connue avant la coupure : ' + money(customer.debt) + '. Les retards ne sont pas vérifiables sans réseau.';
      return;
    }
    const today = localToday();
    const open = (state.sales || []).filter((s) => Number(s.customer_id) === id && s.status !== 'cancelled' && Number(s.remaining_amount || 0) > 0);
    const late = open.filter((s) => s.due_date && String(s.due_date) < today);
    const lateAmount = late.reduce((sum, s) => sum + Number(s.remaining_amount || 0), 0);
    const debt = Number(customer.debt || 0);
    box.hidden = false;
    box.textContent = debt > 0
      ? 'Dette en cours : ' + money(debt) + (late.length ? ' · ⚠️ ' + late.length + ' créance(s) en retard (' + money(lateAmount) + ')' : ' · aucune créance en retard')
      : 'Aucune dette en cours.';
    box.classList.toggle('error', late.length > 0 && isCreditMode());
  }

  function normalizeSearch(value) {
    return String(value || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLocaleLowerCase('fr')
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();
  }

  function productSearchScore(product, q) {
    const name = normalizeSearch(product?.name);
    const brand = normalizeSearch(product?.brand);
    const variant = normalizeSearch(product?.variant);
    const packaging = normalizeSearch(product?.packaging);
    const haystack = [name, brand, variant, packaging].filter(Boolean).join(' ');

    if (!q) return 0;
    if (name === q) return 100;
    if (name.startsWith(q)) return 80;
    if (name.includes(q)) return 60;
    if (haystack.includes(q)) return 40;

    const tokens = q.split(/\s+/).filter(Boolean);
    const matched = tokens.filter((token) => haystack.includes(token)).length;
    return matched ? matched * 10 : 0;
  }

  // Catalogue partagé : on ne propose à la vente que les produits gérés dans
  // la boutique active (in_shop === false = jamais stocké ici).
  function shopProducts() {
    return (Array.isArray(state.products) ? state.products : [])
      .filter((product) => product.in_shop !== false);
  }

  // Onglets : « Tout » + une entrée par catégorie utilisée (+ « Autres »
  // si certains produits n'en ont pas). Masqués tant qu'aucun produit n'est classé.
  function categoryTabs() {
    const products = shopProducts();
    const counts = new Map();
    let others = 0;
    for (const product of products) {
      if (product.category_id) counts.set(product.category_id, (counts.get(product.category_id) || 0) + 1);
      else others++;
    }
    if (!counts.size) return [];
    const names = new Map((state.categories || []).map((c) => [Number(c.id), c.name]));
    const tabs = [...counts]
      .map(([id, count]) => ({ key: String(id), label: names.get(Number(id)) || 'Catégorie', count }))
      .sort((a, b) => a.label.localeCompare(b.label, 'fr'));
    if (others) tabs.push({ key: 'none', label: 'Autres', count: others });
    return [{ key: 'all', label: 'Tout', count: products.length }, ...tabs];
  }

  function inActiveCategory(product) {
    if (activeCategory === 'all') return true;
    if (activeCategory === 'none') return !product.category_id;
    return String(product.category_id || '') === activeCategory;
  }

  // Un sac, son kilo et son demi-kilo forment une seule carte à la caisse.
  function rootOf(product) {
    let root = product;
    for (let i = 0; i < 3 && root.detail_parent_id && productById(root.detail_parent_id); i++) root = productById(root.detail_parent_id);
    return root;
  }
  const rootsOf = (products) => [...new Set(products.map(rootOf))];
  function unitsOf(root) {
    const units = [root];
    for (const unit of units) units.push(...shopProducts().filter((p) => Number(p.detail_parent_id) === Number(unit.id)));
    return units;
  }

  function availableProducts() {
    const q = normalizeSearch(query);
    const products = shopProducts();
    if (!q && activeCategory !== 'all') {
      return products
        .filter(inActiveCategory)
        .sort((a, b) => (sellableStock(a) <= 0) - (sellableStock(b) <= 0)
          || String(a.name).localeCompare(String(b.name), 'fr'));
    }
    if (!q) {
      return [...products]
        .sort((a, b) => (sellableStock(a) <= 0) - (sellableStock(b) <= 0))
        .slice(0, 20);
    }

    return products
      .map((product) => ({
        product,
        score: productSearchScore(product, q),
      }))
      .filter((entry) => entry.score > 0)
      .sort((a, b) => b.score - a.score || String(a.product.name).localeCompare(String(b.product.name), 'fr'))
      .slice(0, 30)
      .map((entry) => entry.product);
  }

  function suggestionProducts() {
    const q = normalizeSearch(query);

    if (!q) return [];

    return shopProducts()
      .map((product) => ({
        product,
        score: productSearchScore(product, q),
      }))
      .filter((entry) => entry.score > 0)
      .sort(
        (a, b) =>
          b.score - a.score ||
          String(a.product.name).localeCompare(
            String(b.product.name),
            'fr'
          )
      )
      .slice(0, 5)
      .map((entry) => entry.product);
  }


  function frequentProducts() {
    const products = shopProducts();

    const ranked = frequentProductIds
      .map((id) =>
        products.find(
          (product) => Number(product.id) === Number(id)
        )
      )
      .filter(Boolean);

    const rankedIds = new Set(
      ranked.map((product) => Number(product.id))
    );

    const fallback = products.filter(
      (product) => !rankedIds.has(Number(product.id))
    );

    // Le Top 10 sert à vendre vite : on n'y met pas les produits en rupture.
    return rootsOf([...ranked, ...fallback]
      .filter((product) => sellableStock(product) > 0))
      .slice(0, 10);
  }

  async function loadFrequentProducts() {
    // A6 : pas d'appel authentifié avant connexion (évite un 401 au chargement).
    if (!(typeof window.whatzabiAccessToken === 'function' && window.whatzabiAccessToken())) {
      frequentProductIds = [];
      return;
    }
    try {
      const rows = await api('/pwa/sales/frequent-products?limit=20');
      frequentProductIds = (rows || []).map((row) => Number(row.product_id));
    } catch {
      frequentProductIds = [];
    }
    renderExpressSale();
  }

  window.whatzabiExpressFrequentIds = (ids) => {
    if (Array.isArray(ids)) frequentProductIds = ids;
    return frequentProductIds;
  };
  window.whatzabiExpressRefreshFrequentProducts =
    loadFrequentProducts;

  function add(productId) {
    if(sent())return toast('Reprends la vente envoyée avant de modifier le panier.');
    const product = state.products.find((p) => Number(p.id) === Number(productId));
    if (!product) return;
    if (sellableStock(product) <= 0) return toast(product.name + ' est en rupture de stock');
    const current = cart.get(product.id);
    const nextQty = (current?.quantity || 0) + 1;
    if (nextQty > availableFor(product)) return toast('Stock insuffisant pour ' + product.name);
    if (current?.priceRequestId && nextQty > Number(current.priceRequestQty || 0)) return toast('Le prix validé vaut pour ' + current.priceRequestQty + ' unité(s). Fais une nouvelle demande pour en vendre plus.');
    cart.set(product.id, { ...current, product, quantity: nextQty });
    renderExpressSale();
  }

  function change(productId, delta) {
    if(sent())return toast('Reprends la vente envoyée avant de modifier le panier.');
    const line = cart.get(Number(productId));
    if (!line) return;
    const nextQty = line.quantity + delta;
    if (delta > 0 && line.priceRequestId && nextQty > Number(line.priceRequestQty || 0)) return toast('Le prix validé vaut pour ' + line.priceRequestQty + ' unité(s). Fais une nouvelle demande pour en vendre plus.');
    if (nextQty <= 0) cart.delete(Number(productId));
    else if (nextQty <= availableFor(line.product)) line.quantity = nextQty;
    else return toast('Stock insuffisant pour ' + line.product.name);
    renderExpressSale();
  }


  function addQuantity(productId, quantity) {
    if(sent())return toast('Reprends la vente envoyée avant de modifier le panier.');
    const product = state.products.find(
      (p) => Number(p.id) === Number(productId)
    );
    if (!product) {
      throw new Error('Produit introuvable dans la boutique active.');
    }

    const qty = Math.max(1, Number(quantity || 1));
    const current = cart.get(product.id);
    const nextQty = (current?.quantity || 0) + qty;
    const stock = availableFor(product);

    if (stock <= 0) {
      throw new Error(product.name + ' est en rupture de stock.');
    }

    if (nextQty > stock) {
      throw new Error(
        'Stock insuffisant pour ' + product.name +
        ' (disponible : ' + stock + ').'
      );
    }

    cart.set(product.id, { ...current, product, quantity: nextQty });
  }

  window.whatzabiExpressVoiceSearch = function(transcript) {
    let value = String(transcript || '').trim();

    value = value.replace(
      /^(cherche|recherche|trouve|affiche|montre(?:-moi)?)\s+/i,
      ''
    ).trim();

    if (!value) {
      throw new Error('Aucun produit à rechercher.');
    }

    query = value;

    const input = $('expressSearch');
    if (input) {
      input.value = value;
    }

    expressStep = 'products';
    showTab('sales');
    renderExpressSale();

    $('sales')?.scrollIntoView({
      behavior: 'smooth',
      block: 'start'
    });

    return {
      query: value,
      result_count: availableProducts().length,
    };
  };


  window.whatzabiExpressAddVoiceLines = function(lines) {
    const requested = Array.isArray(lines) ? lines : [];
    if (!requested.length) {
      throw new Error('Aucun produit vocal à ajouter.');
    }

    // Validation complète avant mutation du panier.
    const simulated = new Map();
    for (const line of requested) {
      const product = state.products.find(
        (p) => Number(p.id) === Number(line.product_id)
      );
      if (!product) {
        throw new Error('Produit vocal introuvable dans la boutique active.');
      }

      const qty = Math.max(1, Number(line.quantity || 1));
      const alreadyInCart = cart.get(product.id)?.quantity || 0;
      const alreadyRequested = simulated.get(product.id) || 0;
      const targetQty = alreadyInCart + alreadyRequested + qty;
      const stock = sellableStock(product, stockLevelsAfter([
        ...[...cart.values()].filter((l) => l.product.id !== product.id).map((l) => [l.product.id, l.quantity]),
        ...[...simulated].filter(([id]) => id !== product.id),
      ]));

      if (stock <= 0) {
        throw new Error(product.name + ' est en rupture de stock.');
      }

      if (targetQty > stock) {
        throw new Error(
          'Stock insuffisant pour ' + product.name +
          ' (demandé : ' + targetQty +
          ', disponible : ' + stock + ').'
        );
      }

      simulated.set(product.id, alreadyRequested + qty);
    }

    for (const line of requested) {
      addQuantity(line.product_id, line.quantity);
    }

    query = '';
    if ($('expressSearch')) $('expressSearch').value = '';
    renderExpressSale();

    return {
      line_count: requested.length,
      total: total(),
      cart_size: cart.size,
    };
  };

  window.whatzabiExpressOpen = function() {
    expressStep = 'products';
    showTab('sales');
    renderExpressSale();
  };

  function cartStats() {
    const lines = [...cart.values()];

    return {
      products: lines.length,
      units: lines.reduce(
        (sum, line) => sum + Number(line.quantity || 0),
        0
      ),
      amount: total(),
    };
  }

  function setExpressStep(step) {
    if (!['products', 'cart', 'payment'].includes(step)) return;

    if ((step === 'cart' || step === 'payment') && !cart.size) {
      step = 'products';
    }

    expressStep = step;
    renderExpressSale();

    $('sales')?.scrollIntoView({
      behavior: 'smooth',
      block: 'start'
    });
  }

  function renderExpressSale() {
    syncDraftScope();
    persistDraft();
    if ([...cart.values()].some(l => l.priceRequest)) startPriceRequestPolling();
    const grid = $('expressProductGrid');
    const cartBox = $('expressCart');

    if (!grid || !cartBox) return;

    const products = rootsOf(availableProducts());
    const frequent = frequentProducts();
    // Un produit à plusieurs unités se choisit sur sa carte, juste en dessous.
    const suggestions = suggestionProducts().filter((p) => unitsOf(rootOf(p)).length === 1);
    const suggestionsBox = $('expressSuggestions');
    const frequentSection = $('expressFrequentSection');
    const frequentGrid = $('expressFrequentGrid');
    const frequentMore = $('expressFrequentMore');
    const allProductsSection =
      $('expressAllProductsSection');

    const tabs = categoryTabs();
    if (activeCategory !== 'all' && !tabs.some((t) => t.key === activeCategory)) activeCategory = 'all';
    const byCategory = activeCategory !== 'all' && query.trim().length === 0;
    const tabsBox = $('expressCategoryTabs');
    if (tabsBox) {
      const scrolled = tabsBox.scrollLeft;
      tabsBox.hidden = tabs.length === 0;
      tabsBox.innerHTML = tabs.map((t) => `
        <button type="button" role="tab" class="express-cat${t.key === activeCategory ? ' active' : ''}"
          data-express-cat="${esc(t.key)}" aria-selected="${t.key === activeCategory ? 'true' : 'false'}">
          ${esc(t.label)} <small>${t.count}</small>
        </button>`).join('');
      tabsBox.scrollLeft = scrolled;
    }

    const familyCard = (units, frequentClass) => `
      <div class="express-product express-family${frequentClass}${units.some((u) => cart.has(u.id)) ? ' in-cart' : ''}">
        <span class="express-product-name">${esc(units[0].name)}</span>
        <small class="express-family-stock">Stock : ${esc(openedStockText(units[0]))}</small>
        ${units.map((u) => {
          const out = sellableStock(u) <= 0;
          const qty = cart.get(u.id)?.quantity || 0;
          const label = `${u.unit || 'unité'} de ${units[0].name}`;
          return `<div class="express-unit" data-unit-row="${u.id}">
            <span class="express-unit-name"><b>${esc(u.unit || 'unité')}</b>${out ? '<small>Rupture</small>' : ''}</span>
            <strong>${money(u.price)}</strong>
            ${!out && qty
              ? `<span class="express-stepper">
                   <button type="button" class="express-step" data-cart-minus="${u.id}" aria-label="Retirer 1 ${esc(label)}">−</button>
                   <b>${qty}</b>
                   <button type="button" class="express-step" data-cart-plus="${u.id}" aria-label="Ajouter 1 ${esc(label)}">+</button>
                 </span>`
              : `<button type="button" class="express-unit-add" data-add-product="${u.id}" aria-label="Ajouter 1 ${esc(label)}"${out ? ' disabled' : ''}>Ajouter</button>`}
          </div>`;
        }).join('')}
      </div>`;

    const productButton = (p, frequentClass = '') => {
      const units = unitsOf(p);
      if (units.length > 1) return familyCard(units, frequentClass);
      const out = sellableStock(p) <= 0;
      const qty = cart.get(p.id)?.quantity || 0;

      return `
        <button
          type="button"
          class="express-product${frequentClass}${out ? ' out-of-stock' : ''}${qty ? ' in-cart' : ''}"
          data-add-product="${p.id}"
          aria-disabled="${out ? 'true' : 'false'}"
        >
          <span class="express-product-name">${esc(p.name)}</span>
          <strong>${p.service?.price_from ? 'dès ' : ''}${money(p.price)}</strong>

          <small>
            ${out
              ? 'Rupture'
              : `${p.service ? esc(stockText(p)) : 'Stock ' + esc(unitCount(sellableStock(p), p.unit))}`}
          </small>

          ${!out && qty
            ? `<span class="express-stepper">
                 <span role="button" tabindex="0" class="express-step" data-cart-minus="${p.id}" aria-label="Retirer une unité de ${esc(p.name)}">−</span>
                 <b>${qty}</b>
                 <span role="button" tabindex="0" class="express-step" data-cart-plus="${p.id}" aria-label="Ajouter une unité de ${esc(p.name)}">+</span>
               </span>`
            : `<span class="express-add">${out ? 'Indisponible' : '+ Ajouter'}</span>`}
        </button>
      `;
    };

    if (suggestionsBox) {
      suggestionsBox.hidden =
        query.trim().length === 0 ||
        suggestions.length === 0;

      suggestionsBox.innerHTML = suggestions
        .map((product) => {
          const out = sellableStock(product) <= 0;

          return `
            <button
              type="button"
              class="express-suggestion${out ? ' out-of-stock' : ''}"
              data-add-product="${product.id}"
              ${out ? 'disabled' : ''}
            >
              <span>
                <strong>${esc(product.name)}</strong>
                <small>
                  ${
                    out
                      ? 'Rupture'
                      : (product.service ? esc(stockText(product)) : `Stock ${esc(unitCount(sellableStock(product), product.unit))}`)
                  }
                </small>
              </span>

              <strong>${money(product.price)}</strong>
            </button>
          `;
        })
        .join('');
    }

    if (allProductsSection) {
      allProductsSection.hidden =
        query.trim().length === 0 &&
        !showAllFrequentProducts &&
        !byCategory;
    }

    if (frequentMore) {
      frequentMore.hidden =
        query.trim().length > 0 ||
        byCategory ||
        shopProducts().length <= 10;

      frequentMore.textContent =
        showAllFrequentProducts ? 'Voir moins' : 'Voir plus';
    }

    if (frequentSection && frequentGrid) {
      frequentSection.hidden =
        query.trim().length > 0 || byCategory || frequent.length === 0;

      frequentGrid.innerHTML = frequent
        .map((p) => productButton(p, ' express-product-frequent'))
        .join('');
    }

    const gridTitle = allProductsSection?.querySelector('.express-section-title strong');
    if (gridTitle) gridTitle.textContent = byCategory ? (tabs.find((t) => t.key === activeCategory)?.label || 'Produits') : 'Produits';
    grid.innerHTML = products.length
      ? products.map((p) => productButton(p)).join('')
      : '<p class="muted express-empty">Aucun produit dans cette boutique.</p>';

    const lines = [...cart.values()];
    const stats = cartStats();
    const levels = cartLevels();
    const left = (product) => Math.max(0, sellableStock(product, levels));

    cartBox.innerHTML = lines.length
      ? lines.map(({ product, quantity, unitPrice, priceReason, priceRequest, priceRequestId }) => `
          <div class="express-line">

            <div class="express-line-main">
              <strong>${esc(product.name)}</strong>
              <small>${money(unitPrice ?? product.price)} × ${quantity}</small>

              ${product.service ? `<small>${esc(stockText(product))}</small>` : `<small class="${left(product) <= Math.max(0, Number(product.threshold || 0)) ? 'express-stock-low' : 'express-stock-left'}">
                Stock : ${esc(unitCount(sellableStock(product), product.unit))} · reste ${left(product)} après cette vente
              </small>`}

              ${unitPrice !== undefined && unitPrice !== Number(product.price)
                ? `<small>Prix catalogue : ${money(product.price)}</small>`
                : ''}

              ${unitPrice !== undefined && unitPrice !== Number(product.price) && priceReason
                ? `<small>Motif : ${esc(priceReason)}</small>`
                : ''}

              ${priceRequest
                ? `<small class="express-price-pending">⏳ Demande à ${money(priceRequest.price)} envoyée : en attente de validation</small>`
                : ''}

              ${priceRequestId
                ? `<small class="express-price-ok">✅ Prix validé pour ${esc(String(priceRequestQtyOf(priceRequestId)))} unité(s) max.</small>`
                : ''}

              <div class="express-price-actions">
                ${priceRequest
                  ? `<button type="button" data-price-req-cancel="${product.id}">Annuler la demande</button>`
                  : `<button
                  type="button"
                  data-price-edit="${product.id}">
                  ${canOverridePrice() ? 'Modifier le prix' : 'Demander un autre prix'}
                </button>`}

                ${unitPrice !== undefined
                  ? `<button type="button"
                       data-price-reset="${product.id}">
                       Prix catalogue
                     </button>`
                  : ''}
              </div>

              ${editingPriceId === Number(product.id) ? `
                <form class="express-price-editor"
                      data-price-form="${product.id}">
                  <label for="expressPrice-${product.id}">
                    ${canOverridePrice() ? 'Nouveau prix unitaire' : 'Prix demandé (unitaire)'}
                  </label>

                  <input
                    id="expressPrice-${product.id}"
                    name="unitPrice"
                    type="number"
                    inputmode="numeric"
                    min="1"
                    step="1"
                    required
                    value="${Number(unitPrice ?? product.price)}">

                  <label for="expressPriceReason-${product.id}">
                    ${canOverridePrice() ? 'Motif du changement de prix (obligatoire)' : 'Motif de la demande (obligatoire)'}
                  </label>

                  <input
                    id="expressPriceReason-${product.id}"
                    name="priceReason"
                    type="text"
                    maxlength="160"
                    autocomplete="off"
                    placeholder="Ex. client fidèle, article abîmé"
                    value="${esc(priceReason ?? '')}">

                  <div>
                    <button type="submit">${canOverridePrice() ? 'Appliquer' : 'Envoyer la demande'}</button>
                    <button type="button" data-price-cancel>
                      Annuler
                    </button>
                  </div>
                </form>
              ` : ''}
            </div>

            <strong class="express-line-total">
              ${money(Number(unitPrice ?? product.price ?? 0) * quantity)}
            </strong>

            <div class="qty-controls">

              <button type="button"
                data-cart-minus="${product.id}"
                aria-label="Retirer une unité">
                −
              </button>

              <strong>${quantity}</strong>

              <button type="button"
                data-cart-plus="${product.id}"
                aria-label="Ajouter une unité">
                +
              </button>

              <button type="button"
                class="express-remove"
                data-cart-remove="${product.id}"
                aria-label="Supprimer du panier">
                🗑
              </button>

            </div>
          </div>
        `).join('')
      : '<p class="muted express-empty">Votre panier est vide.</p>';

    /* Navigation entre les 3 étapes */

    const catalogStep = $('expressCatalogStep');
    const cartStep = $('expressCartStep');
    const paymentStep = $('expressPaymentStep');
    const cartBar = $('expressCartBar');

    if (catalogStep) {
      catalogStep.hidden = expressStep !== 'products';
    }

    if (cartStep) {
      cartStep.hidden = expressStep !== 'cart';
    }

    if (paymentStep) {
      paymentStep.hidden = expressStep !== 'payment';
    }

    if (cartBar) {
      cartBar.hidden =
        expressStep !== 'products' || lines.length === 0;
    }

    /* Bandeau panier */

    if ($('expressCartBarCount')) {
      $('expressCartBarCount').textContent =
        `${stats.products} produit${stats.products > 1 ? 's' : ''}`;
    }

    if ($('expressCartBarUnits')) {
      $('expressCartBarUnits').textContent =
        `${stats.units} unité${stats.units > 1 ? 's' : ''}`;
    }

    if ($('expressCartBarTotal')) {
      $('expressCartBarTotal').textContent = money(stats.amount);
    }

    /* Vue panier */

    if ($('expressTotal')) {
      $('expressTotal').textContent = money(stats.amount);
    }

    if ($('expressCartSummary')) {
      $('expressCartSummary').textContent =
        `${stats.units} unité${stats.units > 1 ? 's' : ''}`;
    }

    if ($('expressCartSummaryTotal')) {
      $('expressCartSummaryTotal').textContent = money(stats.amount);
    }

    const validate = $('expressValidateCart');

    if (validate) {
      validate.disabled = lines.length === 0;
      validate.textContent = lines.length
        ? `Valider le panier · ${money(stats.amount)}`
        : 'Panier vide';
    }

    /* Paiement */

    if ($('expressPaymentTotal')) {
      $('expressPaymentTotal').textContent = money(stats.amount);
    }

    const checkoutButton = $('expressCheckout');

    for(const id of checkoutFields)if($(id))$(id).disabled=!!sent();
    if (checkoutButton) {
      checkoutButton.disabled = lines.length === 0;
      checkoutButton.textContent = lines.length
        ? (sent()?'Reprendre la vente envoyée':`Confirmer la vente · ${money(stats.amount)}`)
        : 'Panier vide';
    }
  }

  async function checkout() {
    if(!navigator.locks)return toast('Navigateur sans verrou de reprise : mets à jour pour confirmer.');
    return navigator.locks.request('whatzabi:express-send:'+activeScope(),()=>checkoutUnlocked());
  }
  async function checkoutUnlocked() {
    syncDraftScope();
    const checkoutScope = cartScope;
    if (!cart.size) return;
    const customerValue = $('expressCustomer').value;
    const customerId = customerValue ? Number(customerValue) : null;
    const channel = $('expressChannel').value;
    const amount = total();
    const dueDate = $('expressDueDate')?.value || null;
    let paidAmount = amount;
    if (channel === 'credit') {
      if (!customerId) return toast('Choisissez un client pour une vente à crédit');
      if (!dueDate) return toast('Choisissez une date d’échéance');
      paidAmount = 0;
    } else if (channel === 'partial') {
      if (!customerId) return toast('Choisissez un client pour un paiement partiel');
      if (!dueDate) return toast('Choisissez une date d’échéance');
      paidAmount = Number($('expressPaidAmount').value);
      if (!Number.isFinite(paidAmount) || paidAmount < 0 || paidAmount > amount) return toast('Montant payé invalide');
    }
    if ((channel === 'credit' || channel === 'partial') && dueDate < localToday()) return toast('L’échéance ne peut pas être dans le passé.');
    const paymentReference = paidAmount > 0 && $('expressDepositChannel').value === 'mobile_money' ? ($('expressPaymentReference')?.value || '').trim() : '';
    const tendered=$('expressTendered').value===''?paidAmount:Number($('expressTendered').value);
    if(channel==='cash' && $('expressDepositChannel').value==='cash' && (!Number.isSafeInteger(tendered) || tendered<paidAmount)) return toast('Les espèces remises doivent couvrir le montant affecté à la vente.');
    persistDraft();
    const pendingKey='whatzabi:express-sent:v1:'+checkoutScope;
    let pending;try {pending=JSON.parse(localStorage.getItem(pendingKey)||'null');} catch(_){return toast('Opération envoyée illisible : rapprochement requis.');}
    if (!pending && !await commercialConfirm('Confirmer la vente remise', {total:amount,paid:paidAmount,remaining:amount-paidAmount,channel:paidAmount>0?($('expressDepositChannel').selectedOptions[0]?.textContent||$('expressDepositChannel').value)+(paymentReference?' · réf. '+paymentReference:''):'aucun',tendered:channel==='cash' && $('expressDepositChannel').value==='cash'?tendered:null,lines:[...cart.values()].map(l=>l.quantity+' × '+l.product.name)})) return;
    const offlineManager =
      window.WhatzabiOfflineSales;

    if (!offlineManager) {
      return toast(
        'Service de vente hors ligne indisponible'
      );
    }

    const offlineSaleId = pending?.offline_sale_id || draftId || offlineManager.uuid();

    const salePayload = pending || {
      occurred_at: new Date().toISOString(),
      customer_id: customerId,
      items: [...cart.values()].map(
        ({ product, quantity, unitPrice, priceReason, priceRequestId }) => ({
          product_id: product.id,
          quantity,
          ...(unitPrice !== undefined
            ? { unit_price: unitPrice }
            : {}),
          ...(unitPrice !== undefined && unitPrice !== Number(product.price) && priceReason
            ? { price_reason: priceReason }
            : {}),
          ...(unitPrice !== undefined && unitPrice !== Number(product.price) && priceRequestId
            ? { price_request_id: priceRequestId }
            : {}),
        })
      ),
      paid_amount: paidAmount,
      payment_channel:
        channel === 'credit' ? 'cash' : $('expressDepositChannel').value,
      ...(paymentReference ? { payment_reference: paymentReference } : {}),
      due_date:
        channel === 'credit' ||
        channel === 'partial'
          ? dueDate
          : null,
      offline_sale_id: offlineSaleId,
    };

    const merchantId =
      Number(state.merchant?.id || 0);

    const shopId =
      Number(state.merchant?.shop_id || 0);

    $('expressCheckout').disabled = true;

    try {
      localStorage.setItem(pendingKey,JSON.stringify(salePayload));
      const receipt = await api('/pwa/sales', {
        requireJsonResponse:true,
        method: 'POST',
        body: JSON.stringify(
          salePayload
        ),
      });

      if (!receipt || receipt.offline_sale_id!==offlineSaleId || !Number.isSafeInteger(receipt.id) || receipt.total_amount!==amount) throw Error('Reçu de vente non conforme. Même identité conservée.');
      if(activeScope()!==checkoutScope) return;
      localStorage.removeItem(pendingKey);
      commercialReceipt('Vente remise',receipt);
      finishDraft(checkoutScope);
      editingPriceId = null;
      expressStep = 'products';
      query = '';
      $('expressSearch').value = '';

      if ($('expressDueDate')) {
        $('expressDueDate').value = '';
      }

      await refresh();

      syncExpressCustomers();
      renderExpressSale();

      toast(
        'Vente express enregistrée'
      );

      await loadFrequentProducts();
    } catch (error) {
      /*
       * Une réponse HTTP signifie que le serveur
       * a bien répondu : validation, droits,
       * stock insuffisant, conflit, etc.
       *
       * Elle ne doit donc jamais devenir une
       * "vente offline".
       */
      if(activeScope()!==checkoutScope) return;
      if ([400,422].includes(error?.status)) {localStorage.setItem(pendingKey+':refused:'+offlineSaleId,JSON.stringify(salePayload));localStorage.removeItem(pendingKey);draftId=null;persistDraft();}
      if (error?.isHttpError) {
        toast(error.message);
        renderExpressSale();
        return;
      }

      /*
       * Seules les vraies erreurs réseau sont
       * sauvegardées dans IndexedDB.
       */
      if (!merchantId || !shopId) {
        toast(
          'Connexion perdue. Sélectionnez une boutique avant une vente hors ligne.'
        );

        renderExpressSale();
        return;
      }

      try {
        const queued = await offlineManager.enqueue({
          receipt: {
            lines: salePayload.items.map((item) => {
              const product = productById(item.product_id);
              return { name: product?.name || 'Produit #' + item.product_id, quantity: item.quantity,
                price: Number(item.unit_price ?? product?.price ?? 0) };
            }),
            customer: state.customers.find((c) => Number(c.id) === Number(salePayload.customer_id))?.name || null,
            shop: state.merchant?.active_shop_name || state.merchant?.shop_name || null,
            currency: state.currencyContext?.shop_currency || 'XOF',
          },
          offline_sale_id:
            offlineSaleId,
          merchant_id:
            merchantId,
          shop_id:
            shopId,
          payload:
            salePayload,
        });

        // Le téléphone retire tout de suite la vente de son stock affiché.
        applyStockLevels(stockLevelsAfter(salePayload.items.map((i) => [i.product_id, i.quantity])));
        localStorage.removeItem(pendingKey); // Identity and immutable payload now live in the existing durable outbox.
        finishDraft(checkoutScope);
      editingPriceId = null;
        expressStep = 'products';
        query = '';
        $('expressSearch').value = '';

        if ($('expressDueDate')) {
          $('expressDueDate').value = '';
        }

        syncExpressCustomers();
        renderExpressSale();

        toast(
          'Vente enregistrée hors ligne. Elle partira au retour du réseau.'
        );
        window.whatzabiPendingSales?.offer(queued);
      } catch (offlineError) {
        toast(
          'Impossible de sauvegarder la vente hors ligne : ' +
          offlineError.message
        );

        renderExpressSale();
      }
    }
  }

  function syncExpressCustomers() {
    const select = $('expressCustomer');
    if (!select) return;
    const selected = restoredCustomer || select.value;
    select.innerHTML = '<option value="">Vente comptoir — sans client</option>' + state.customers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
    if ([...select.options].some((o) => o.value === selected)) { select.value = selected; restoredCustomer=''; }
  }

  document.addEventListener('click', (event) => {
    if(sent() && event.target.closest('[data-price-edit],[data-price-cancel],[data-price-reset],[data-cart-plus],[data-cart-minus],[data-cart-remove]'))return toast('Vente envoyée : reprendre la même opération.');
    const edit = event.target.closest('[data-price-edit]');

    if (edit) {
      editingPriceId = Number(edit.dataset.priceEdit);
      renderExpressSale();

      $('expressPrice-' + editingPriceId)?.focus();
      $('expressPrice-' + editingPriceId)?.select();
      return;
    }

    if (event.target.closest('[data-price-cancel]')) {
      editingPriceId = null;
      return renderExpressSale();
    }

    const reset = event.target.closest('[data-price-reset]');

    if (reset) {
      const line = cart.get(Number(reset.dataset.priceReset));
      if (line) { delete line.unitPrice; delete line.priceReason; delete line.priceRequestId; delete line.priceRequestQty; delete line.priceRequest; }

      editingPriceId = null;
      return renderExpressSale();
    }
    const plus = event.target.closest('[data-cart-plus]');
    if (plus) return change(plus.dataset.cartPlus, 1);

    const minus = event.target.closest('[data-cart-minus]');
    if (minus) return change(minus.dataset.cartMinus, -1);

    const addBtn = event.target.closest('[data-add-product]');
    if (addBtn) return add(addBtn.dataset.addProduct);

    const remove = event.target.closest('[data-cart-remove]');
    if (remove) {
      cart.delete(Number(remove.dataset.cartRemove));
      return renderExpressSale();
    }
  });
  document.addEventListener('submit', (event) => {
    const form = event.target.closest('[data-price-form]');
    if(form && sent()){event.preventDefault();return toast('Vente envoyée : prix conservé.');}
    if (!form) return;

    event.preventDefault();

    const line = cart.get(Number(form.dataset.priceForm));
    if (!line) return;

    const raw = form.elements.unitPrice.value.trim();
    const price = Number(raw);

    if (!raw || !Number.isSafeInteger(price) || price <= 0) {
      return toast(
        'Saisissez un prix unitaire entier supérieur à zéro.'
      );
    }

    const reason = String(form.elements.priceReason?.value || '').trim().slice(0, 160);
    if (price !== Number(line.product.price) && !reason) {
      return toast('Indiquez le motif du changement de prix.');
    }

    if (!canOverridePrice() && price !== Number(line.product.price)) {
      void sendPriceRequest(line, price, reason);
      return;
    }

    line.unitPrice = price;
    if (price !== Number(line.product.price)) line.priceReason = reason;
    else delete line.priceReason;
    delete line.priceRequestId; delete line.priceRequestQty;
    editingPriceId = null;
    renderExpressSale();
  });

  // --- Demande de prix du vendeur : envoi, attente de la décision, usage de l'accord ---
  function canOverridePrice() { return can('sale.price_override'); }
  function priceRequestQtyOf(id) { return approvedQty.get(id) ?? [...cart.values()].find(l => l.priceRequestId === id)?.priceRequestQty ?? '?'; }

  async function sendPriceRequest(line, price, reason) {
    try {
      const req = await api('/pwa/price-requests', {
        method: 'POST',
        body: JSON.stringify({
          product_id: line.product.id, quantity: line.quantity, requested_price: price, reason,
        }),
      });
      line.priceRequest = { id: req.id, price: req.requested_price, quantity: req.quantity };
      editingPriceId = null;
      toast('Demande envoyée au gérant. Vous pouvez continuer, le prix s’appliquera dès qu’il l’accepte.');
      renderExpressSale();
      startPriceRequestPolling();
    } catch (error) {
      toast(error?.message || 'Demande impossible pour le moment.');
    }
  }

  function startPriceRequestPolling() {
    if (priceRequestTimer) return;
    priceRequestTimer = setInterval(pollPriceRequests, 6000);
  }
  async function pollPriceRequests() {
    const waiting = [...cart.values()].filter(l => l.priceRequest);
    if (!waiting.length) { clearInterval(priceRequestTimer); priceRequestTimer = null; return; }
    try {
      const data = await api('/pwa/price-requests');
      let changed = false;
      for (const line of waiting) {
        const found = data.items.find(i => i.id === line.priceRequest.id);
        if (!found || found.status === 'pending') continue;
        if (found.status === 'approved') {
          line.unitPrice = found.requested_price;
          line.priceReason = found.reason;
          line.priceRequestId = found.id;
          line.priceRequestQty = found.quantity;
          approvedQty.set(found.id, found.quantity);
          toast('Prix accepté : ' + money(found.requested_price) + '.');
        } else {
          toast(found.status === 'rejected' ? 'Prix refusé par le gérant.' : 'Demande expirée, refaites-la si besoin.');
        }
        delete line.priceRequest;
        changed = true;
      }
      if (changed) renderExpressSale();
    } catch { /* réseau instable : on réessaie au prochain tour */ }
  }
  document.addEventListener('click', async (event) => {
    const cancelBtn = event.target.closest('[data-price-req-cancel]');
    if (!cancelBtn) return;
    const line = cart.get(Number(cancelBtn.dataset.priceReqCancel));
    if (!line?.priceRequest) return;
    try { await api(`/pwa/price-requests/${line.priceRequest.id}/cancel`, { method: 'POST' }); } catch { /* déjà décidée : le prochain relevé tranchera */ }
    delete line.priceRequest;
    renderExpressSale();
  });

  $('expressSearch')?.addEventListener('input', (event) => { query = event.target.value; if (query.trim()) activeCategory = 'all'; renderExpressSale(); });
  $('expressCategoryTabs')?.addEventListener('click', (event) => {
    const tab = event.target.closest('[data-express-cat]');
    if (!tab) return;
    activeCategory = tab.dataset.expressCat || 'all';
    query = '';
    if ($('expressSearch')) $('expressSearch').value = '';
    renderExpressSale();
  });

  $('expressFrequentMore')?.addEventListener('click', () => {
    showAllFrequentProducts = !showAllFrequentProducts;
    renderExpressSale();
  });
  for(const id of checkoutFields) $(id)?.addEventListener('input',()=>{syncCreditFields();persistDraft();});
  $('expressChannel')?.addEventListener('change', ()=>{syncCreditFields();persistDraft();});
  $('expressCustomer')?.addEventListener('change', ()=>{syncCreditFields();persistDraft();});
  $('expressDepositChannel')?.addEventListener('change', syncCreditFields);
  document.querySelectorAll('[data-due-days]').forEach((button) => {
    button.addEventListener('click', () => setDueDateDays(button.dataset.dueDays));
  });
  $('expressCartBar')?.addEventListener(
    'click',
    () => setExpressStep('cart')
  );

  $('expressBackToProducts')?.addEventListener(
    'click',
    () => setExpressStep('products')
  );

  $('expressValidateCart')?.addEventListener(
    'click',
    () => setExpressStep('payment')
  );

  $('expressBackToCart')?.addEventListener(
    'click',
    () => setExpressStep('cart')
  );

  let customerReturn=null;
  $('expressNewCustomer')?.addEventListener('click',()=>{
    persistDraft();const form=$('customerForm'),home=document.createComment('customer-form-home');form.before(home);
    const dialog=document.createElement('dialog');dialog.className='commercial-confirm';
    const title=document.createElement('h2');title.textContent='Nouveau client';
    const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Revenir à la vente';
    const scope=activeScope();
    const close=()=>{home.replaceWith(form);dialog.close();dialog.remove();customerReturn=null;window.whatzabiNewCustomerContext=null;$('expressNewCustomer').focus();};
    cancel.onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();close();});
    dialog.append(title,form,cancel);document.body.append(dialog);dialog.showModal();$('customerName').focus();
    customerReturn={scope,close};
    window.whatzabiNewCustomerContext={requirePhone:isCreditMode(),select:(customer)=>window.whatzabiCustomerCreated?.(customer)};
  });
  window.whatzabiCustomerCreated=customer=>{
    if(!customerReturn || customerReturn.scope!==activeScope()) return;
    syncExpressCustomers();$('expressCustomer').value=String(customer.id);persistDraft();customerReturn.close();syncCreditFields();
  };
  $('expressCheckout')?.addEventListener('click', checkout);

  $('expressVoice')?.addEventListener(
    'click',
    () => $('voiceNavBtn')?.click()
  );
  window.whatzabiPrepareSale = ({product,quantity,customer,paid,channel}) => {
    syncDraftScope();
    if(cart.size || sent())return toast('Une vente est déjà préparée ou envoyée. Reprends-la avant de préparer une autre vente.');
    cart.set(product.id,{product,quantity,unitPrice:product.price});
    $('expressCustomer').value=customer?String(customer):'';
    $('expressChannel').value=paid===product.price*quantity?'cash':paid===0?'credit':'partial';
    $('expressPaidAmount').value=String(paid);$('expressDepositChannel').value=channel;
    $('expressDueDate').value='';$('expressTendered').value='';expressStep='payment';
    $('saleForm').closest('details').open=false;persistDraft();renderExpressSale();
    $('expressCheckout').focus();toast('Vente préparée. Vérifiez la situation et l’échéance avant confirmation.');
  };
  // Rendez-vous terminé : le service est au panier, la cliente ou le client déjà choisi.
  window.whatzabiExpressFromAppointment = (productId, customerId) => {
    if (sent()) { toast('Terminez d’abord la vente en cours.'); return false; }
    const before = cart.get(Number(productId))?.quantity || 0;
    add(productId);
    if ((cart.get(Number(productId))?.quantity || 0) === before) return false;
    if (customerId) $('expressCustomer').value = String(customerId);
    expressStep = 'cart';
    showTab('sales');
    persistDraft();
    renderExpressSale();
    return true;
  };
  window.whatzabiExpressAddScannedProduct = function(productId) {
    add(productId);
    expressStep = 'products';
    showTab('sales');
    renderExpressSale();
  };

  $('expressScan')?.addEventListener('click', () => {
    if (typeof window.whatzabiStartSaleBarcodeScan === 'function') {
      window.whatzabiStartSaleBarcodeScan();
    } else {
      toast('Scanner de vente indisponible.');
    }
  });

  const originalRender = render;
  render = function () {
    originalRender();
    syncExpressCustomers();
    renderExpressSale();
    syncCreditFields();
  };
  syncExpressCustomers();
  syncCreditFields();
  renderExpressSale();
  // Les produits fréquents sont chargés par refresh() une fois connecté (A6).
})();
