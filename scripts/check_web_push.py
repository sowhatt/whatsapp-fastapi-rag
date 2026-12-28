"""Vérifie la configuration des notifications (lecture seule, aucun secret affiché).

    python -m scripts.check_web_push
"""
from __future__ import annotations

import base64
import os

from app.shared.notifications.push_endpoint import (
    InvalidPushEndpoint, PushPolicyUnavailable, allowed_host_suffixes, validate_push_endpoint,
)

# Services utilisés par les navigateurs : iPhone et Safari, Chrome et Android, Firefox, Edge.
PROVIDERS = ("web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com", "wns2-par02p.notify.windows.com")


def main() -> int:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from py_vapid import Vapid

    try:
        print("hôtes autorisés :", ", ".join(allowed_host_suffixes()))
        for host in PROVIDERS:
            try:
                validate_push_endpoint(f"https://{host}/test")
                print(f"{host} : accepté")
            except InvalidPushEndpoint:
                print(f"{host} : REFUSÉ")
    except PushPolicyUnavailable:
        print("hôtes autorisés : CONFIGURATION INVALIDE")
    try:
        key = Vapid.from_string((os.getenv("WEB_PUSH_VAPID_PRIVATE_KEY") or "").strip())
        point = key.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        same = base64.urlsafe_b64encode(point).rstrip(b"=").decode() == (os.getenv("WEB_PUSH_VAPID_PUBLIC_KEY") or "").strip().rstrip("=")
        print("clés :", "cohérentes" if same else "NE CORRESPONDENT PAS")
    except Exception as exc:  # noqa: BLE001
        print("clés : ILLISIBLES", type(exc).__name__)
    subject = (os.getenv("WEB_PUSH_VAPID_SUBJECT") or "").strip()
    print("contact :", "valide" if subject.startswith("https://") or (subject.startswith("mailto:") and "@" in subject) else "INVALIDE",
          "(adresse locale)" if subject.endswith((".local", "localhost", "example.com", ".test")) else "")
    return 0  # diagnostic seulement : ne bloque jamais un déploiement


if __name__ == "__main__":
    raise SystemExit(main())
