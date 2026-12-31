// Où se trouve l'atelier : position prise sur place par le téléphone, repère écrit, et choix de la montrer ou non.
(() => {
  const S = window.whatzabiServices;
  const allowed = () => S.active() && can('settings.update');

  function open() {
    const saved = S.desk()?.location;
    let place = saved?.latitude != null ? { latitude: saved.latitude, longitude: saved.longitude } : null;
    const box = S.dialog('Mon adresse et l’itinéraire', `
      <p class="muted field-wide">Mettez-vous devant votre atelier ou votre salon, puis enregistrez la position. Vos clients auront un bouton « Itinéraire ».</p>
      <div class="field-wide location-block"><button type="button" class="ghost" data-locate></button>
        <p data-place role="status" aria-live="polite"></p>
        <div class="desk-actions"><a class="desk-link" data-map target="_blank" rel="noopener">Vérifier sur la carte</a><button type="button" class="ghost" data-clear>Effacer la position</button></div></div>
      <label class="field field-wide"><span>Repère pour vous trouver</span><textarea name="landmark" rows="2" maxlength="200" placeholder="Ex. en face de la pharmacie, portail bleu">${esc(saved?.landmark || '')}</textarea></label>
      <label class="desk-check field-wide"><input name="is_public" type="checkbox"${saved?.is_public ? ' checked' : ''}><span>Montrer la position et le repère à mes clients</span></label>
      <p class="muted small field-wide">Sans cette case, personne d’autre que vous ne les voit. Si vous travaillez chez vous, c’est l’adresse de votre maison qui sera visible.</p>`);
    const f = box.querySelector('form').elements, part = (name) => box.querySelector(`[data-${name}]`);
    const say = (text) => { part('place').textContent = text; };

    function draw(text) {
      part('locate').textContent = place ? '📍 Reprendre la position ici' : '📍 Enregistrer ma position ici';
      part('map').hidden = part('clear').hidden = !place;
      if (place) part('map').href = `https://www.google.com/maps/search/?api=1&query=${place.latitude},${place.longitude}`;
      say(text ?? (place ? 'Position enregistrée.' : 'Aucune position enregistrée.'));
    }
    part('clear').addEventListener('click', () => { place = null; draw('Position effacée. Touchez « Enregistrer » pour confirmer.'); });
    part('locate').addEventListener('click', () => {
      if (!navigator.geolocation) return say('Ce téléphone ne donne pas sa position. Écrivez un repère.');
      part('locate').disabled = true;
      say('Recherche de votre position…');
      navigator.geolocation.getCurrentPosition(({ coords }) => {
        if (!box.open) return;
        part('locate').disabled = false;
        place = { latitude: Number(coords.latitude.toFixed(6)), longitude: Number(coords.longitude.toFixed(6)) };
        const metres = Math.round(coords.accuracy);
        draw(metres > 60 ? `Position peu précise, à ${metres} mètres près. Sortez à l’air libre et recommencez, ou vérifiez sur la carte.`
          : `Position trouvée, à ${metres} mètres près. Vérifiez sur la carte, puis enregistrez.`);
      }, (error) => {
        if (!box.open) return;
        part('locate').disabled = false;
        say(error.code === 1 ? 'Votre téléphone refuse de donner la position. Autorisez-la dans ses réglages, puis réessayez.'
          : 'Position introuvable. Activez la localisation, sortez à l’air libre, puis réessayez.');
      }, { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
    });
    draw();
    S.onSubmit(box, async () => {
      if (f.is_public.checked && !place && !f.landmark.value.trim()) throw new Error('Enregistrez la position ou écrivez un repère avant de les montrer.');
      S.setDesk(await api('/pwa/service-desk/location', { method: 'PUT', body: JSON.stringify({ ...place, landmark: f.landmark.value, is_public: f.is_public.checked }) }));
      toast(S.desk().location?.is_public ? 'Enregistré. Vos clients peuvent vous trouver.' : 'Enregistré, sans le montrer à vos clients');
      paint();
    });
  }

  function paint() {
    $('moreLocation').hidden = !allowed();
    const place = S.desk()?.location;
    $('moreLocationInfo').textContent = !place ? 'Aider vos clients à vous trouver' : place.is_public ? 'Visible par vos clients' : 'Enregistré, non visible par vos clients';
  }
  $('moreLocation').addEventListener('click', open);
  window.addEventListener('whatzabi:trade', paint);

  /** À ajouter à un message : le chemin pour venir, si le commerçant a choisi de le montrer. */
  window.whatzabiWayText = () => {
    const place = S.desk()?.location;
    if (!place?.is_public) return '';
    return `${place.landmark ? ` Repère : ${place.landmark.replace(/[\s.]+$/, '')}.` : ''}${place.directions_url ? ` Itinéraire : ${place.directions_url}` : ''}`;
  };
})();
