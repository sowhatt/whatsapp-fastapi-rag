import {el} from './ui.js';
import {api} from '../api.js';
import {hold} from '../store.js';

// Réduit la photo sur le téléphone (économise la data) puis renvoie du base64 JPEG sans préfixe.
export async function compressImage(file, maxSide, quality = 0.8) {
  if (!file || !file.type.startsWith('image/')) throw new Error('Choisissez une photo (JPEG, PNG ou WebP).');
  let bitmap;
  try { bitmap = await createImageBitmap(file, {imageOrientation:'from-image'}); }
  catch { throw new Error('Cette photo ne peut pas être lue. Essayez-en une autre.'); }
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  return canvas.toDataURL('image/jpeg', quality).split(',')[1];
}

const LIMITS = {logo: 400, banner: 1600, product: 1000};

// Bouton « Choisir une photo » : compresse, envoie, puis appelle onDone(image_url).
export function photoPicker({kind, productId = null, label, onDone, onError}) {
  const input = el('input', {type:'file', accept:'image/*', class:'file-input', hidden:''});
  const button = el('button', {type:'button', class:'secondary', onclick:() => { hold('photo', true); input.click(); }}, label);
  input.addEventListener('cancel', () => hold('photo', false));
  input.addEventListener('change', async () => {
    const file = input.files && input.files[0]; input.value = '';
    if (!file) { hold('photo', false); return; }
    button.disabled = true; const original = button.textContent; button.textContent = 'Envoi…';
    try {
      const data = await compressImage(file, LIMITS[kind]);
      const res = await api('/media', {method:'POST', body:JSON.stringify({kind, product_id:productId, data})});
      onDone(res.image_url);
    } catch (error) { onError(error.message); }
    finally { hold('photo', false); button.disabled = false; button.textContent = original; }
  });
  return el('span', {}, button, input);
}

export async function removePhoto(kind, productId = null) {
  await api('/media/remove', {method:'POST', body:JSON.stringify({kind, product_id:productId})});
}
