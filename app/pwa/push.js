(() => {
  // Notifications push : l'appareil s'abonne, le serveur envoie (ex. demande de prix au patron).
  const item = document.getElementById('morePush');
  if (!item) return;
  const statusEl = document.getElementById('pushStatus');
  const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const ua = navigator.userAgent || '';
  const isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  let busy = false;
  let available = null;
  let lastToken = '';

  const say = (text) => { if (statusEl) statusEl.textContent = text; };

  function keyBytes(base64) {
    const pad = '='.repeat((4 - (base64.length % 4)) % 4);
    const raw = atob((base64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
  }

  async function currentSubscription() {
    const reg = await navigator.serviceWorker.ready;
    return { reg, sub: await reg.pushManager.getSubscription() };
  }

  async function sendToServer(sub) {
    const json = sub.toJSON();
    await api('/pwa/push/subscribe', {
      method: 'POST',
      body: JSON.stringify({ endpoint: json.endpoint, keys: json.keys, user_agent: ua.slice(0, 200) }),
    });
  }

  async function refresh() {
    if (!supported) {
      say(isIOS && !standalone
        ? "Sur iPhone : ajoutez d'abord l'app à l'écran d'accueil (Partager → Sur l'écran d'accueil)."
        : "Ce navigateur ne gère pas les notifications.");
      return;
    }
    if (isIOS && !standalone) {
      say("Ajoutez l'app à l'écran d'accueil (Partager → Sur l'écran d'accueil), puis rouvrez-la ici.");
      return;
    }
    if (Notification.permission === 'denied') {
      say('Bloquées dans les réglages du téléphone : autorisez-les pour Whatzabi.');
      return;
    }
    try {
      const { sub } = await currentSubscription();
      if (sub && Notification.permission === 'granted') {
        try { await sendToServer(sub); } catch (e) { /* hors ligne : on réessaiera */ }
        say('Activées sur cet appareil. Touchez pour désactiver.');
      } else {
        say('Désactivées. Touchez pour recevoir les alertes.');
      }
    } catch (e) {
      say('Indisponibles pour le moment.');
    }
  }

  async function toggle() {
    if (busy || !supported) { refresh(); return; }
    if (isIOS && !standalone) { refresh(); return; }
    busy = true;
    try {
      const { reg, sub } = await currentSubscription();
      if (sub) {
        try { await api('/pwa/push/unsubscribe', { method: 'POST', body: JSON.stringify({ endpoint: sub.endpoint }) }); } catch (e) { /* ignoré */ }
        await sub.unsubscribe();
        say('Désactivées sur cet appareil.');
        return;
      }
      const info = await api('/pwa/push/public-key');
      if (!info || !info.enabled) { say("Pas encore disponibles sur le serveur."); return; }
      const permission = await Notification.requestPermission();
      if (permission !== 'granted') { say('Refusées. Vous pouvez les autoriser dans les réglages du téléphone.'); return; }
      const created = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(info.public_key) });
      await sendToServer(created);
      say('Activées sur cet appareil. Touchez pour désactiver.');
      try { await api('/pwa/push/test', { method: 'POST' }); } catch (e) { /* l'essai est facultatif */ }
    } catch (e) {
      say("Impossible d'activer les notifications. Réessayez.");
    } finally {
      busy = false;
    }
  }

  item.addEventListener('click', toggle);

  // Après connexion (ou changement de compte) : rattache l'appareil au compte courant.
  setInterval(() => {
    const t = typeof token !== 'undefined' ? token : '';
    if (t && t !== lastToken) { lastToken = t; refresh(); openFromUrl(); }
    if (!t) lastToken = '';
  }, 2000);

  function openTab(name) {
    const button = document.querySelector(`[data-open-tab="${name}"]`);
    if (button) button.click();
  }

  // Fenêtre « Bilan du jour » : affichée au clic sur la notification de 19h.
  async function showDigest() {
    const t = typeof token !== 'undefined' ? token : '';
    if (!t) return;
    let box = document.getElementById('digestModal');
    if (!box) {
      box = document.createElement('div');
      box.id = 'digestModal';
      box.style.cssText = 'position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.45);display:flex;align-items:flex-end;justify-content:center';
      document.body.appendChild(box);
    }
    box.innerHTML = '<div style="background:#fff;width:100%;max-width:480px;border-radius:18px 18px 0 0;padding:18px 18px 24px"><p>Chargement du bilan…</p></div>';
    try {
      const response = await fetch('/pwa/push/digest', { headers: { Authorization: 'Bearer ' + t } });
      if (!response.ok) throw new Error('indisponible');
      const data = await response.json();
      const esc = (v) => String(v).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      box.innerHTML = '<div style="background:#fff;width:100%;max-width:480px;border-radius:18px 18px 0 0;padding:18px 18px 24px">' +
        '<h3 style="margin:0 0 2px">' + esc(data.title) + '</h3><p class="muted" style="margin:0 0 12px">' + esc(data.date) + '</p>' +
        data.lines.map((l) => '<div style="display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-top:1px solid #e3ecea"><span>' + esc(l.label) + '</span><strong style="text-align:right">' + esc(l.value) + '</strong></div>').join('') +
        '<button type="button" class="primary-action" data-digest-close style="margin-top:14px;width:100%">Fermer</button></div>';
    } catch (e) {
      box.innerHTML = '<div style="background:#fff;width:100%;max-width:480px;border-radius:18px 18px 0 0;padding:18px 18px 24px"><p>Bilan indisponible pour le moment.</p><button type="button" class="primary-action" data-digest-close style="width:100%">Fermer</button></div>';
    }
  }
  window.whatzabiShowDigest = showDigest;
  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-digest-close]')) document.getElementById('digestModal')?.remove();
  });

  function openFromUrl() {
    const name = new URLSearchParams(location.search).get('open');
    if (!name) return;
    if (name === 'digest') showDigest(); else openTab(name);
    history.replaceState(null, '', location.pathname);
  }

  navigator.serviceWorker?.addEventListener('message', (event) => {
    if (!event.data || event.data.type !== 'push-open') return;
    if (event.data.view === 'digest') showDigest();
    else if (event.data.tab) openTab(event.data.tab);
  });

  // Appelé par logout() : retire cet appareil du compte qui se déconnecte.
  window.whatzabiPush = {
    /** 'on', 'off', 'install' (iPhone sans icône), ou null quand rien ne peut être proposé. */
    async state() {
      if (isIOS && !standalone) return 'install';
      if (!supported || Notification.permission === 'denied') return null;
      if (available === null) available = await api('/pwa/push/public-key').then((info) => Boolean(info?.enabled)).catch(() => null);
      if (!available) return null;
      const reg = await navigator.serviceWorker.getRegistration('/auth/');
      return Notification.permission === 'granted' && await reg?.pushManager.getSubscription() ? 'on' : 'off';
    },
    async toggle() { await toggle(); return statusEl?.textContent || ''; },
    async forget(sessionToken) {
      try {
        const { sub } = await currentSubscription();
        if (!sub || !sessionToken) return;
        await fetch('/pwa/push/unsubscribe', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + sessionToken },
          body: JSON.stringify({ endpoint: sub.endpoint }),
        });
      } catch (e) { /* ignoré */ }
    },
  };
})();
