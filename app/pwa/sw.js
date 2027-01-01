const CACHE = 'whatzabi-pwa-v141-retours-20270101';
const ASSETS = [
  '/auth/express-sale.css?v=7-categories-20261208',
  '/auth/app',
  '/auth/styles.css?v=78-retours-20270101',
  '/auth/offline-start.js?v=1-horsligne-20261229',
  '/auth/retail.js?v=1-detail-20261229',
  '/auth/app.js?v=91-retours-20270101',
  '/auth/categories.js?v=1-categories-20261208',
  '/auth/product-categories.js?v=1-classement-20261215',
  '/auth/customer-statement.js?v=2-mesures-20261231',
  '/auth/onboarding.js?v=3-retours-20270101',
  '/auth/offline-sales.js?v=5-recu-20261229',
  '/auth/express-sale.js?v=29-metiers-20261231',
  '/auth/smart-catalog.js?v=51-categories-20261208',
  '/auth/quick-auth.js?v=2',
  '/auth/passkeys.js?v=1',
  '/auth/pending-sales.js?v=1-recu-20261229',
  '/auth/unit-picker.js?v=2-retours-20270101',
  '/auth/labels.js?v=3-retours-20270101',
  '/auth/calculator.js?v=2-calculatrice-20261119',
  '/auth/purchases.js?v=34-metiers-20261231',
  '/auth/team.js?v=1-equipe-20261123',
  '/auth/price-changes.js?v=2-prix-20261125',
  '/auth/price-requests.js?v=1-demandes-20261125',
  '/auth/push.js?v=4-retours-20270101',
  '/auth/cash-register.js?v=4-accueil-20261123',
  '/auth/inventory.js?v=6-services-20261231',
  '/auth/activity.js?v=1-journal-20261219',
  '/auth/services.js?v=5-retours-20270101',
  '/auth/agenda.js?v=3-atelier-20261231',
  '/auth/deliveries.js?v=3-atelier-20261231',
  '/auth/location.js?v=1-atelier-20261231',
  '/auth/measures.js?v=2-mesures-20261231',
  '/auth/quotes.js?v=5-mesures-20261231',
  '/auth/metiers.js?v=7-retours-20270101',
  '/auth/online-shop.js?v=3-atelier-20261231',
  '/auth/manifest.webmanifest',
  '/auth/icon.svg',
  // Whatzabi Service : même application, autre accueil et autres couleurs.
  '/auth/metiers',
  '/auth/styles.css?v=78-retours-20270101&app=metiers',
  '/auth/express-sale.css?v=7-categories-20261208&app=metiers',
  '/auth/metiers.webmanifest',
  '/auth/metiers-icon.svg',
];
// Pages qui s'ouvrent sans réseau, chacune avec sa propre copie.
const PAGES = ['/auth/app', '/auth/metiers'];


// CacheStorage is only an asset store. Never touch IndexedDB or client outboxes.
function generation(name) {
  const match = /^whatzabi-pwa-v(\d+)-/.exec(name);
  return match ? Number(match[1]) : null;
}
const GENERATION = generation(CACHE);

async function pruneObsoleteAssets() {
  const keys = await caches.keys();
  await Promise.all(keys.filter(key => {
    const version = generation(key);
    return version !== null && version < GENERATION;
  }).map(key => caches.delete(key)));
}

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    // Corrected releases never replace a newer installed generation.
    // Operational rollback must also keep this worker (legacy code lacks this guard).
    if ((await caches.keys()).some(key => generation(key) > GENERATION)) {
      throw new Error('Refusing obsolete worker: newer generation exists');
    }
    try {
      const cache = await caches.open(CACHE);
      await cache.addAll(ASSETS.map(url =>
        new Request(new URL(url, self.location.origin), { cache: 'reload' })
      ));
    } catch (error) {
      await caches.delete(CACHE);
      throw error;
    }
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    await pruneObsoleteAssets();
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  // A legacy worker can finish an untracked cache.put after our activation.
  // Sweep again on controlled traffic; a stale cache is NEVER used for fallback.
  const cleanup = pruneObsoleteAssets();
  event.waitUntil(cleanup);
  const url = new URL(event.request.url);
  // L'icône ou un lien peut ouvrir l'application avec des paramètres : c'est la même page.
  const shell = event.request.mode === 'navigate' && PAGES.includes(url.pathname);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin ||
      event.request.headers.has('Authorization') ||
      url.pathname.startsWith('/auth/quick/') || url.pathname === '/auth/passkeys' ||
      url.pathname.startsWith('/auth/passkeys/') ||
      !(shell || ASSETS.includes(url.pathname + url.search))) {
    return;
  }
  // Vary (Origin, Accept-Encoding) ne change pas le contenu : l'ignorer évite un refus sur iPhone.
  const copy = async () => (await caches.open(CACHE)).match(shell ? url.pathname : event.request, { ignoreVary: true });
  event.respondWith((async () => {
    // Fichiers versionnés : leur contenu ne change jamais. Mode avion : inutile d'attendre un échec.
    if (url.search.startsWith('?v=') || !navigator.onLine) {
      const saved = await copy().catch(() => null);
      if (saved) return saved;
    }
    // Réseau très lent : sans réponse au bout de 5 s, on sert la copie de cette version.
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 5000);
    try {
      // Precache is immutable for this generation: no asynchronous runtime writes
      // that could resurrect a retired worker's cache or mix asset generations.
      return await fetch(event.request, { cache: 'no-store', signal: abort.signal });
    } catch (error) {
      const cached = await copy();
      if (cached) return cached;
      if (abort.signal.aborted) return fetch(event.request, { cache: 'no-store' });
      throw error;
    } finally {
      clearTimeout(timer); // le corps d'une réponse commencée n'est jamais coupé
    }
  })());
});


// Notifications push : affichage et ouverture de l'écran concerné.
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (error) { data = {}; }
  event.waitUntil(self.registration.showNotification(data.title || 'Whatzabi', {
    body: data.body || '',
    tag: data.tag || undefined,
    icon: '/auth/icon.svg',
    badge: '/auth/icon.svg',
    data: { url: data.url || '/auth/app', tab: data.tab || null, view: data.view || null },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const { url, tab, view } = event.notification.data || {};
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const open = windows.find((client) => client.url.startsWith(self.location.origin));
    if (open) {
      await open.focus();
      if (tab || view) open.postMessage({ type: 'push-open', tab, view });
      return;
    }
    await self.clients.openWindow(url || '/auth/app');
  })());
});
