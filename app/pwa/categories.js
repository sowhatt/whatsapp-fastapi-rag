// Catégories de produits : liste partagée, création à la volée et suggestion.
// Utilisé par la fiche produit, le scan de facture et les onglets de vente express.
(() => {
  const norm = (value) => String(value || '')
    .normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toLocaleLowerCase('fr').replace(/[^a-z0-9]+/g, ' ').trim();
  const clean = (value) => String(value || '').replace(/\s+/g, ' ').trim().slice(0, 100);

  const list = () => (Array.isArray(state.categories) ? state.categories : []);

  function renderOptions() {
    let datalist = document.getElementById('categoryOptions');
    if (!datalist) {
      datalist = document.createElement('datalist');
      datalist.id = 'categoryOptions';
      document.body.appendChild(datalist);
    }
    datalist.innerHTML = list().map((c) => `<option value="${esc(c.name)}"></option>`).join('');
  }

  async function load() {
    try {
      const rows = await api('/pwa/categories');
      state.categories = Array.isArray(rows) ? rows : [];
    } catch {
      state.categories = list();
    }
    renderOptions();
    return state.categories;
  }

  function nameOf(id) {
    const found = list().find((c) => Number(c.id) === Number(id));
    return found ? found.name : '';
  }

  function find(name) {
    const key = norm(name);
    return key ? list().find((c) => norm(c.name) === key) || null : null;
  }

  // Retourne l'identifiant de la catégorie, en la créant si elle n'existe pas.
  async function ensure(name) {
    const label = clean(name);
    if (!label) return null;
    const known = find(label);
    if (known) return known.id;
    try {
      const created = await api('/pwa/categories', { method: 'POST', body: JSON.stringify({ name: label }) });
      state.categories = [...list(), created];
      renderOptions();
      return created.id;
    } catch (error) {
      await load();
      const again = find(label);
      if (again) return again.id;
      throw error;
    }
  }

  // Suggestion : la catégorie des produits déjà classés dont le nom ressemble le plus.
  function suggest(productName) {
    const tokens = norm(productName).split(' ').filter((t) => t.length >= 3);
    if (!tokens.length) return '';
    const scores = new Map();
    for (const product of Array.isArray(state.products) ? state.products : []) {
      if (!product.category_id) continue;
      const words = new Set(norm(product.name).split(' '));
      const shared = tokens.filter((t) => words.has(t)).length;
      if (shared) scores.set(product.category_id, (scores.get(product.category_id) || 0) + shared);
    }
    let best = null;
    for (const [id, score] of scores) if (!best || score > best.score) best = { id, score };
    return best ? nameOf(best.id) : '';
  }

  window.whatzabiCategories = { load, list, nameOf, find, ensure, suggest, renderOptions, norm };
  renderOptions();
})();
