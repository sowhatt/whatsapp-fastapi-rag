// In-memory only. Never persist merchant data or credentials in browser storage.
export const state = {bootstrap: null, installPrompt: null};
export function clearState() { state.bootstrap = null; }
// Travail en cours (texte non enregistré, photo en cours d'envoi) : la page ne doit pas être effacée.
const holds = new Set();
export function hold(key, on) { if (on) holds.add(key); else holds.delete(key); }
export const isHeld = () => holds.size > 0;
export const releaseAll = () => holds.clear();
