"""Réglages de la vitrine modifiables par le commerçant (« Ma boutique »).

Liste fermée : jamais de CSS libre, jamais de slug ni d'identifiant de commerçant.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.domains.online.internal.models import OnlineStore

# Couleurs prédéfinies (toutes assez sombres pour un texte blanc lisible).
PALETTE = (
    ("#0f766e", "Émeraude"), ("#15803d", "Vert"), ("#1d4ed8", "Bleu"), ("#7c3aed", "Violet"),
    ("#be185d", "Rose"), ("#c2410c", "Orange"), ("#b91c1c", "Rouge"), ("#171717", "Noir"),
)
_COLORS = {value for value, _ in PALETTE}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
EDITABLE = {"display_name", "description", "primary_color", "contact_whatsapp", "address", "city"}


def normalize_whatsapp(value, *, country_code: str = "BJ") -> str | None:
    """Renvoie « +<chiffres> » ou None si vide ; lève ValueError si le numéro est inutilisable."""
    raw = str(value or "").strip()
    if not raw:
        return None
    if any(ch not in "+0123456789 .-()" for ch in raw):
        raise ValueError("Numéro WhatsApp invalide : utilisez seulement des chiffres, par exemple +229 01 97 00 00 00.")
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.startswith("+"):
        pass
    elif raw.startswith("00"):
        digits = digits[2:]
    elif country_code == "BJ" and len(digits) == 10 and digits.startswith("01"):
        digits = "229" + digits  # numéro béninois à 10 chiffres saisi sans l'indicatif
    else:
        raise ValueError("Ajoutez l'indicatif du pays au numéro WhatsApp, par exemple +229 01 97 00 00 00.")
    if not 8 <= len(digits) <= 15:
        raise ValueError("Ce numéro WhatsApp semble incomplet ou trop long.")
    return "+" + digits


def _text(value, *, label: str, limit: int, required: bool = False) -> str | None:
    cleaned = " ".join(_CONTROL.sub(" ", str(value or "")).split())
    if not cleaned:
        if required:
            raise ValueError(f"{label} : ce champ est obligatoire.")
        return None
    if len(cleaned) > limit:
        raise ValueError(f"{label} : {limit} caractères au maximum.")
    return cleaned


def update_store_profile(*, store: OnlineStore, fields: dict, db: Session) -> OnlineStore:
    unknown = set(fields) - EDITABLE
    if unknown:
        raise ValueError("Paramètres non autorisés.")
    changes: dict = {}
    if "display_name" in fields:
        name = _text(fields["display_name"], label="Nom de la boutique", limit=150, required=True)
        if len(name) < 2:
            raise ValueError("Nom de la boutique : 2 caractères au minimum.")
        changes["display_name"] = name
    if "description" in fields:
        # La description garde ses retours à la ligne éventuels aplatis : une seule ligne, lisible partout.
        changes["description"] = _text(fields["description"], label="Description", limit=500)
    if "address" in fields:
        changes["address"] = _text(fields["address"], label="Adresse", limit=300)
    if "city" in fields:
        changes["city"] = _text(fields["city"], label="Ville", limit=120)
    if "primary_color" in fields:
        color = fields["primary_color"]
        if color in (None, ""):
            changes["primary_color"] = None
        elif isinstance(color, str) and color.lower() in _COLORS:
            changes["primary_color"] = color.lower()
        else:
            raise ValueError("Couleur non disponible : choisissez-en une dans la liste.")
    if "contact_whatsapp" in fields:
        changes["contact_whatsapp"] = normalize_whatsapp(fields["contact_whatsapp"], country_code=store.country_code)
    for key, value in changes.items():
        setattr(store, key, value)
    db.commit()
    db.refresh(store)
    return store


def store_profile_view(store: OnlineStore) -> dict:
    return {
        "display_name": store.display_name, "description": store.description or "",
        "primary_color": store.primary_color, "contact_whatsapp": store.contact_whatsapp or "",
        "address": store.address or "", "city": store.city or "",
        "slug": store.slug, "public_path": f"/shop/{store.slug}",
        "palette": [{"value": value, "label": label} for value, label in PALETTE],
    }
