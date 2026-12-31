"""Contrôle réel du fond blanc (Photoroom) sur 4 photos de démonstration. Consomme 4 images de l’abonnement.

À lancer dans le service : python -m scripts.check_photo_cutout. Résultats dans le bucket, dossier essai-qualite/.
Ne refait rien si le contrôle a déjà tourné (fichier essai-qualite/fini.txt).
"""
import time
from pathlib import Path
from app.domains.online.internal import photo_cutout as p, media_storage as m
s = m.get_storage()
print("cutout enabled", p.enabled(), p.ENDPOINT, flush=True)
if s and p.enabled() and s.get("essai-qualite/fini.txt") is None:
    s.put("essai-qualite/fini.txt", b"1", "text/plain")
    log = []
    for n in ("huile-tournesol-main","huile","bissap","riz"):
        t = time.time()
        try:
            r = p._call_provider(Path(f"app/domains/online/public/demo_images/{n}.jpg").read_bytes(),"image/jpeg")
            s.put(f"essai-qualite/{n}.jpg", p._on_white_square(r), "image/jpeg")
            log.append(f"{n} ok {time.time()-t:.1f}s")
        except Exception as e:  # noqa: BLE001 - le journal garde la cause
            log.append(f"{n} {type(e).__name__} {e}")
    s.put("essai-qualite/journal.txt", "\n".join(log).encode(), "text/plain")
