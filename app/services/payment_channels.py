"""Référentiel unique des moyens de paiement (canaux de trésorerie).

Codes canoniques enregistrés en base :
  cash          -> Espèces
  mobile_money  -> Mobile Money (MTN, Moov, Celtiis…)
  card          -> Carte
  bank_transfer -> Virement / banque

Les anciens codes (mtn_momo, moov_money, bank, …) restent acceptés en entrée
et sont convertis ; toute autre valeur est refusée (422 côté API).

Valeurs spéciales NON stockées comme canal de trésorerie et conservées par les
chemins qui les utilisent (elles ne passent pas par validate_channel) :
  - "credit" / "unknown" : intentions du bot WhatsApp et achats (aucun
    paiement inventé tant que le canal n'est pas précisé) ;
  - vente à crédit sans acompte : payment_channel reste "cash" par défaut
    dans SaleCreate mais aucun encaissement n'est créé (paid_amount = 0).
"""
from __future__ import annotations

import unicodedata

CHANNEL_LABELS: dict[str, str] = {
    "cash": "Espèces",
    "mobile_money": "Mobile Money",
    "card": "Carte",
    "bank_transfer": "Virement / banque",
}
CANONICAL_CHANNELS = frozenset(CHANNEL_LABELS)

ALIASES: dict[str, str] = {
    "especes": "cash", "espece": "cash", "liquide": "cash", "comptant": "cash",
    "mobile money": "mobile_money", "mobilemoney": "mobile_money", "momo": "mobile_money",
    "mtn_momo": "mobile_money", "mtn": "mobile_money", "mtn momo": "mobile_money",
    "moov_money": "mobile_money", "moov": "mobile_money", "moov money": "mobile_money",
    "flooz": "mobile_money", "celtiis": "mobile_money", "celtiis_cash": "mobile_money",
    "orange_money": "mobile_money", "wave": "mobile_money",
    "carte": "card", "carte bancaire": "card", "cb": "card",
    "bank": "bank_transfer", "banque": "bank_transfer", "virement": "bank_transfer",
    "transfer": "bank_transfer", "virement bancaire": "bank_transfer",
}

INVALID_CHANNEL_MESSAGE = (
    "Moyen de paiement inconnu. Valeurs acceptées : "
    "cash (Espèces), mobile_money (Mobile Money), card (Carte), "
    "bank_transfer (Virement / banque)."
)


class PaymentChannelError(ValueError):
    pass


def _key(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.replace("-", " ").split())


def canonical_channel(value: object) -> str | None:
    """Code canonique ou None si la valeur est inconnue."""
    key = _key(value)
    if key.replace(" ", "_") in CANONICAL_CHANNELS:
        return key.replace(" ", "_")
    return ALIASES.get(key) or ALIASES.get(key.replace(" ", "_"))


def validate_channel(value: object) -> str:
    """Normalise une valeur reçue ; lève PaymentChannelError si inconnue."""
    channel = canonical_channel(value)
    if channel is None:
        raise PaymentChannelError(INVALID_CHANNEL_MESSAGE)
    return channel


def guess_channel(value: object, default: str = "cash") -> str:
    """Normalisation tolérante pour le texte libre (bot WhatsApp)."""
    channel = canonical_channel(value)
    if channel:
        return channel
    key = _key(value)
    if any(w in key for w in ("moov", "mtn", "momo", "flooz", "celtiis", "mobile")):
        return "mobile_money"
    if any(w in key for w in ("banque", "bank", "virement")):
        return "bank_transfer"
    if "carte" in key or "card" in key:
        return "card"
    return default


def channel_label(value: object) -> str:
    channel = canonical_channel(value)
    return CHANNEL_LABELS.get(channel or "", str(value or ""))
