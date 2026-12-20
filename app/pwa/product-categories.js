// Catégories à l'écran Produits : filtre par catégorie, gestion (créer, renommer, supprimer)
// et classement de plusieurs produits d'un coup (ex. Homme, Femme, Garçon, Fille).
(() => {
  const NONE = 'none';
  let active = 'all';
  let renamingId = null;
  let confirmId = null;
  let classifyOpen = false;
  const picked = new Set();

  const cats = () => window.whatzabiCategories?.list() || [];
  const products = () => (Array.isArray(state.products) ? state.products : []);
  const countFor = (list, id) => list.filter((p) => Number(p.category_id) === Number(id)).length;
  const unclassified = (list) => list.filter((p) => !p.category_id);
  const norm = (v) => window.whatzabiCategories?.norm(v) || String(v || '').toLowerCase();
  const el = (id) => document.getElementById(id);

  function notify(message) {
    if (typeof toast === 'function') return toast(message);
    const status = el('categoryManagerStatus');
    if (status) { status.textContent = message; status.hidden = false; }
  }

  function renderBar(list) {
    const bar = el('productCategoryBar');
    const open = el('categoryManageOpen');
    const canEdit = typeof can === 'function' && can('product.update');
    if (open) open.hidden = !canEdit;
    if (!bar) return;
    const categories = cats();
    if (!categories.length) { bar.hidden = true; bar.innerHTML = ''; active = 'all'; return; }
    if (active !== 'all' && active !== NONE && !categories.some((c) => Number(c.id) === Number(active))) active = 'all';
    const chip = (key, label, n) => `<button type="button" class="pcat-chip${String(active) === String(key) ? ' active' : ''}" data-pcat="${esc(key)}">${esc(label)} <span>${n}</span></button>`;
    const none = unclassified(list).length;
    bar.innerHTML = chip('all', 'Tous', list.length)
      + categories.map((c) => chip(c.id, c.name, countFor(list, c.id))).join('')
      + (none && none < list.length ? chip(NONE, 'Sans catégorie', none) : '');
    bar.hidden = false;
  }

  // Appelé par l'écran Produits avec la liste complète ; renvoie la liste filtrée.
  function filter(list) {
    renderBar(list);
    if (active === 'all') return list;
    if (active === NONE) return unclassified(list);
    return list.filter((p) => Number(p.category_id) === Number(active));
  }

  function label(product) {
    const name = window.whatzabiCategories?.nameOf(product.category_id) || '';
    return name;
  }

  // ---- Fenêtre « Catégories » ----
  function renderManager() {
    const box = el('categoryManagerList');
    if (!box) return;
    const list = products();
    const rows = cats().map((c) => {
      const n = countFor(list, c.id);
      if (renamingId === c.id) {
        return `<li class="pcat-row"><input type="text" class="pcat-rename" data-pcat-rename-input="${c.id}" value="${esc(c.name)}" maxlength="100" aria-label="Nouveau nom">
          <button type="button" data-pcat-save="${c.id}">Enregistrer</button><button type="button" class="ghost" data-pcat-cancel>Annuler</button></li>`;
      }
      const del = confirmId === c.id
        ? `<button type="button" class="danger" data-pcat-delete="${c.id}">Confirmer</button>`
        : `<button type="button" class="ghost" data-pcat-ask-delete="${c.id}">Supprimer</button>`;
      return `<li class="pcat-row"><div class="pcat-name"><strong>${esc(c.name)}</strong><small>${n} produit${n > 1 ? 's' : ''}</small></div>
        <div class="pcat-actions"><button type="button" class="ghost" data-pcat-rename="${c.id}">Renommer</button>${del}</div></li>`;
    });
    box.innerHTML = rows.length ? rows.join('') : '<li class="muted">Aucune catégorie pour le moment.</li>';
    if (confirmId) {
      const c = cats().find((x) => x.id === confirmId);
      const n = c ? countFor(list, c.id) : 0;
      const note = el('categoryManagerStatus');
      if (note) { note.textContent = `Supprimer « ${c?.name || ''} » ? Ses ${n} produit${n > 1 ? 's' : ''} resteront, sans catégorie.`; note.hidden = false; }
    }
    renderClassify();
  }

  function renderClassify() {
    const box = el('categoryClassify');
    if (!box) return;
    const target = el('categoryClassifyTarget');
    if (target) {
      const current = target.value;
      target.innerHTML = '<option value="">Choisir une catégorie…</option>' + cats().map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
      if (current && cats().some((c) => String(c.id) === current)) target.value = current;
    }
    const only = el('categoryClassifyOnlyNone')?.checked !== false;
    const q = norm(el('categoryClassifySearch')?.value || '');
    const list = products().filter((p) => (!only || !p.category_id) && (!q || norm(`${p.name} ${p.brand || ''}`).includes(q)));
    const items = el('categoryClassifyItems');
    if (items) {
      items.innerHTML = list.length ? list.map((p) => `<label class="pcat-pick"><input type="checkbox" data-pcat-pick="${p.id}" ${picked.has(p.id) ? 'checked' : ''}>
        <span>${esc(p.name)}</span><small>${esc(label(p) || 'Sans catégorie')}</small></label>`).join('')
        : '<p class="muted">Aucun produit à classer.</p>';
    }
    const go = el('categoryClassifyGo');
    if (go) {
      const name = cats().find((c) => String(c.id) === (target?.value || ''))?.name;
      go.disabled = !picked.size || !target?.value;
      go.textContent = picked.size && name ? `Classer ${picked.size} produit${picked.size > 1 ? 's' : ''} dans « ${name} »` : 'Classer les produits cochés';
    }
  }

  function openManager() {
    renamingId = null; confirmId = null; picked.clear();
    const status = el('categoryManagerStatus'); if (status) status.hidden = true;
    renderManager();
    el('categoryManagerSheet').hidden = false;
  }
  function closeManager() { const s = el('categoryManagerSheet'); if (s) s.hidden = true; }

  async function reload() {
    await window.whatzabiCategories.load();
    if (typeof refresh === 'function') await refresh();
    renderManager();
  }

  async function addCategory() {
    const input = el('categoryNewName');
    const name = (input?.value || '').trim();
    if (!name) return;
    try { await window.whatzabiCategories.ensure(name); input.value = ''; await reload(); }
    catch (error) { notify(error?.message || 'Création impossible.'); }
  }

  async function classify() {
    const target = Number(el('categoryClassifyTarget')?.value || 0);
    if (!target || !picked.size) return;
    const go = el('categoryClassifyGo'); if (go) go.disabled = true;
    let done = 0; let failed = 0;
    for (const id of [...picked]) {
      try { await api(`/pwa/products/${id}`, { method: 'PATCH', body: JSON.stringify({ category_id: target }) }); done += 1; picked.delete(id); }
      catch { failed += 1; }
    }
    await reload();
    notify(failed ? `${done} classé(s), ${failed} en échec.` : `${done} produit${done > 1 ? 's' : ''} classé${done > 1 ? 's' : ''}.`);
  }

  document.addEventListener('click', async (event) => {
    const t = event.target.closest?.('button, [data-pcat]');
    if (!t) return;
    if (t.dataset.pcat !== undefined) { active = t.dataset.pcat === 'all' || t.dataset.pcat === NONE ? t.dataset.pcat : Number(t.dataset.pcat); render(); return; }
    if (t.id === 'categoryManageOpen') return openManager();
    if (t.id === 'categoryManagerClose') return closeManager();
    if (t.id === 'categoryNewAdd') return addCategory();
    if (t.id === 'categoryClassifyGo') return classify();
    if (t.dataset.pcatRename !== undefined) { renamingId = Number(t.dataset.pcatRename); confirmId = null; return renderManager(); }
    if (t.dataset.pcatCancel !== undefined) { renamingId = null; return renderManager(); }
    if (t.dataset.pcatAskDelete !== undefined) { confirmId = Number(t.dataset.pcatAskDelete); renamingId = null; return renderManager(); }
    if (t.dataset.pcatSave !== undefined) {
      const id = Number(t.dataset.pcatSave);
      const name = (document.querySelector(`[data-pcat-rename-input="${id}"]`)?.value || '').trim();
      try { await api(`/pwa/categories/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }); renamingId = null; await reload(); }
      catch (error) { notify(error?.message || 'Renommage impossible.'); }
      return;
    }
    if (t.dataset.pcatDelete !== undefined) {
      const id = Number(t.dataset.pcatDelete);
      try { await api(`/pwa/categories/${id}`, { method: 'DELETE' }); confirmId = null; if (active === id) active = 'all'; const s = el('categoryManagerStatus'); if (s) s.hidden = true; await reload(); }
      catch (error) { notify(error?.message || 'Suppression impossible.'); }
    }
  });

  document.addEventListener('change', (event) => {
    const t = event.target;
    if (t.dataset?.pcatPick !== undefined) { const id = Number(t.dataset.pcatPick); t.checked ? picked.add(id) : picked.delete(id); renderClassify(); }
    else if (t.id === 'categoryClassifyTarget' || t.id === 'categoryClassifyOnlyNone') renderClassify();
  });
  document.addEventListener('input', (event) => { if (event.target.id === 'categoryClassifySearch') renderClassify(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Enter' && event.target.id === 'categoryNewName') { event.preventDefault(); addCategory(); } });

  window.whatzabiProductCats = { filter, label, open: openManager };
})();
