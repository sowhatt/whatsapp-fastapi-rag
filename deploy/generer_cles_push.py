#!/usr/bin/env python3
"""Génère une paire de clés VAPID pour les notifications push.

Usage local (sur ton Mac, dans le dossier du projet) :
  python deploy/generer_cles_push.py            # écrit les deux lignes dans le terminal
  python deploy/generer_cles_push.py --env      # imprime seulement des lignes KEY=valeur (pour un export shell)

La clé privée ne doit JAMAIS être collée dans une conversation ni dans le dépôt.
"""
import base64
import sys

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def generate() -> dict:
    vapid = Vapid()
    vapid.generate_keys()
    public = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    private = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    return {"VAPID_PUBLIC_KEY": b64(public), "VAPID_PRIVATE_KEY": b64(private)}


if __name__ == "__main__":
    keys = generate()
    for name, value in keys.items():
        print(f"{name}={value}")
    if "--env" not in sys.argv:
        print("\nGarde la clé privée pour toi : elle va uniquement dans les variables Railway.", file=sys.stderr)
