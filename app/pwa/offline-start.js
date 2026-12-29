// Ouverture sans réseau : dernière copie du catalogue, gardée sur CE téléphone.
// Elle ne contient ni mot de passe ni PIN, ni téléphone de client. Elle est liée
// à la session (empreinte du jeton) et effacée à la déconnexion.
(() => {
  'use strict';
  const HOUR = 3600 * 1000;
  // Même limite que le serveur pour une vente envoyée après coup.
  const MAX_AGE = 72 * HOUR;

  async function storage(mode, operation) {
    const db = await new Promise((resolve, reject) => {
      const request = indexedDB.open('whatzabi-offline-start', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('snapshot');
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction('snapshot', mode);
        const request = operation(tx.objectStore('snapshot'));
        tx.oncomplete = () => resolve(request.result);
        tx.onerror = tx.onabort = () => reject(tx.error);
      });
    } finally { db.close(); }
  }

  const save = (data) => storage('readwrite', (store) => store.put({ ...data, verifiedAt: Date.now() }, 'last'));
  const clear = () => storage('readwrite', (store) => store.delete('last')).catch(() => {});

  /** Copie utilisable pour cette session, sinon null (autre compte, trop ancienne…). */
  async function load(fingerprint) {
    try {
      const data = await storage('readonly', (store) => store.get('last'));
      if (!data || data.fingerprint !== fingerprint) return null;
      const age = Date.now() - data.verifiedAt;
      return age > -HOUR && age < MAX_AGE ? data : null;
    } catch { return null; }
  }

  window.WhatzabiOfflineStart = { save, load, clear };
})();
