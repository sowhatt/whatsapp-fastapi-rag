(() => {
  // Écran Équipe : invitation par lien (l'employé choisit son mot de passe), rôles, suspension.
  if (!$('staff')) return;
  const ROLE_LABEL = { OWNER: 'Propriétaire', MANAGER: 'Gérant', SELLER: 'Vendeur' };
  const STATUS = {
    active: ['Actif', ''],
    invited: ['Invitation envoyée', 'warn'],
    invitation_expired: ['Invitation expirée', 'warn'],
    suspended: ['Suspendu', 'off'],
  };
  let members = [];
  let limits = null;
  const errText = (e) => e?.body?.detail?.message || e?.message || 'Erreur';

  function inviteUrl(token) { return `${location.origin}/auth/activation#token=${encodeURIComponent(token)}`; }

  function showLink(member, token) {
    const url = inviteUrl(token);
    const msg = `Bonjour ${member.full_name}, voici ton invitation pour rejoindre la boutique sur Whatzabi. `
      + `Ouvre ce lien et choisis ton mot de passe (valable 48 h) : ${url}`;
    const digits = String(member.phone_number || '').replace(/\D/g, '');
    $('staffLinkText').textContent = `Envoie ce lien à ${member.full_name} (48 h). Il ne s'affiche qu'une fois.`;
    $('staffLinkWhatsapp').href = `https://wa.me/${digits}?text=${encodeURIComponent(msg)}`;
    $('staffLinkCopy').dataset.url = url;
    $('staffLinkBox').hidden = false;
    $('staffLinkBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function render() {
    const manage = can('staff.manage');
    $('staffAddBox').hidden = !manage;
    if (limits) {
      $('staffSummary').textContent = `Formule ${limits.plan_label} · ${limits.used}/${limits.limit} membre(s) d'équipe`;
    }
    const full = limits && limits.used >= limits.limit;
    $('staffInviteBtn').disabled = !!full;
    if (full) $('staffStatus').textContent = limits.limit === 0
      ? 'Ta formule ne comprend pas d’équipe. Passe à une formule supérieure pour inviter quelqu’un.'
      : 'Limite d’équipe atteinte pour ta formule.';
    $('staffList').innerHTML = members.map((m) => {
      const [label, cls] = STATUS[m.status] || STATUS.active;
      const owner = m.role === 'OWNER';
      let actions = '';
      if (manage && !owner) {
        if (m.status === 'invited' || m.status === 'invitation_expired') {
          actions += `<button type="button" class="ghost" data-staff-act="invite" data-id="${m.id}">Nouveau lien</button>`;
        } else if (m.status === 'suspended') {
          actions += `<button type="button" class="ghost" data-staff-act="reactivate" data-id="${m.id}">Réactiver</button>`;
        } else {
          const other = m.role === 'SELLER' ? 'MANAGER' : 'SELLER';
          actions += `<button type="button" class="ghost" data-staff-act="role" data-role="${other}" data-id="${m.id}">Passer ${ROLE_LABEL[other].toLowerCase()}</button>`;
          actions += `<button type="button" class="ghost" data-staff-act="suspend" data-id="${m.id}">Suspendre</button>`;
        }
      }
      return `<div class="staff-card"><strong>${esc(m.full_name)}</strong>`
        + `<span class="muted small">${ROLE_LABEL[m.role] || esc(m.role)} · ${esc(m.phone_number || '')}</span>`
        + `<span class="staff-badge ${cls}">${label}</span>`
        + (actions ? `<div class="staff-actions">${actions}</div>` : '') + '</div>';
    }).join('') || '<p class="muted">Aucun membre.</p>';
  }

  async function load() {
    if (!can('staff.read')) return;
    try {
      [members, limits] = await Promise.all([api('/pwa/staff'), api('/pwa/staff/limits')]);
      render();
    } catch (e) { toast(errText(e)); }
  }

  $('staffInviteBtn').addEventListener('click', async () => {
    const full_name = $('staffName').value.trim();
    const phone_number = $('staffPhone').value.trim();
    if (!full_name || !phone_number) { $('staffStatus').textContent = 'Nom et téléphone sont obligatoires.'; return; }
    $('staffInviteBtn').disabled = true;
    try {
      const res = await api('/pwa/staff/invitations', {
        method: 'POST',
        body: JSON.stringify({ full_name, phone_number, role: $('staffRole').value }),
      });
      $('staffName').value = ''; $('staffPhone').value = ''; $('staffStatus').textContent = '';
      showLink(res.member, res.token);
    } catch (e) { $('staffStatus').textContent = errText(e); }
    await load();
  });

  $('staffList').addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-staff-act]');
    if (!btn) return;
    const id = btn.dataset.id;
    const act = btn.dataset.staffAct;
    try {
      if (act === 'invite') {
        const res = await api(`/pwa/staff/${id}/invitation`, { method: 'POST' });
        showLink(res.member, res.token);
      } else if (act === 'role') {
        await api(`/pwa/staff/${id}/role`, { method: 'PATCH', body: JSON.stringify({ role: btn.dataset.role }) });
      } else if (act === 'suspend') {
        if (!confirm('Suspendre ce membre ? Il ne pourra plus se connecter.')) return;
        await api(`/pwa/staff/${id}/suspend`, { method: 'POST' });
      } else if (act === 'reactivate') {
        await api(`/pwa/staff/${id}/reactivate`, { method: 'POST' });
      }
    } catch (e) { toast(errText(e)); }
    await load();
  });

  $('staffLinkCopy').addEventListener('click', async (event) => {
    try { await navigator.clipboard.writeText(event.currentTarget.dataset.url); toast('Lien copié'); }
    catch (e) { toast('Copie impossible : utilise WhatsApp'); }
  });
  $('staffLinkHide').addEventListener('click', () => { $('staffLinkBox').hidden = true; $('staffLinkText').textContent = ''; });

  const baseShowTab = window.showTab;
  window.showTab = function (name) {
    baseShowTab(name);
    if (name === 'staff') void load();
    else if (name !== 'staff') $('staffLinkBox').hidden = true;
  };
})();
