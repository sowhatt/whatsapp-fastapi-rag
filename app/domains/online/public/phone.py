"""Numéro de téléphone de l'acheteur : vérifié à la commande, car le commerçant doit pouvoir le joindre."""
from __future__ import annotations

# Nombre de chiffres après l'indicatif pour les pays courants de la clientèle ; ailleurs, règle générale.
_LENGTHS = {"229": 10, "228": 8, "225": 10, "221": 9, "226": 8, "227": 8, "223": 8, "234": 10, "233": 9, "33": 9}
_OLD_BENIN = "24569"  # premiers chiffres des anciens numéros béninois à 8 chiffres
_ALLOWED = set("+0123456789 .-()/\u00a0\u202f")


def normalize_customer_phone(value: str, *, country_code: str = "BJ") -> str:
    """Renvoie « +<indicatif><numéro> » ; lève ValueError avec une phrase claire si le numéro est inutilisable."""
    raw = str(value or "").strip()
    digits = "".join(ch for ch in raw if ch in "0123456789")
    if not digits or any(ch not in _ALLOWED for ch in raw):
        raise ValueError("Écrivez votre numéro de téléphone avec des chiffres, par exemple 01 97 00 00 00.")
    if raw.startswith("+"):
        international = digits
    elif raw.startswith("00"):
        international = digits[2:]
    elif country_code == "BJ" and len(digits) == 10 and digits.startswith("01"):
        international = "229" + digits
    elif country_code == "BJ" and len(digits) == 8 and digits[0] in _OLD_BENIN:
        international = "22901" + digits  # ancien numéro béninois : 01 s'ajoute devant depuis fin 2024
    elif country_code == "BJ" and digits.startswith("229") and len(digits) in {11, 13}:
        international = digits
    elif country_code == "BJ" and digits.startswith("01"):
        raise ValueError("Ce numéro de téléphone est incomplet ou trop long : un numéro béninois a 10 chiffres.")
    else:
        raise ValueError("Vérifiez votre numéro de téléphone. Hors du Bénin, ajoutez l'indicatif, par exemple +33 6 12 34 56 78."
                         if country_code == "BJ" else "Ajoutez l'indicatif du pays à votre numéro de téléphone.")
    if international.startswith("229") and len(international) == 11 and international[3] in _OLD_BENIN:
        international = "22901" + international[3:]
    for prefix, length in _LENGTHS.items():
        if international.startswith(prefix):
            local = international[len(prefix):]
            if prefix == "33" and len(local) == 10 and local.startswith("0"):
                local = local[1:]  # +33 (0)6 …
            if len(local) != length:
                raise ValueError(f"Ce numéro de téléphone est incomplet ou trop long : il faut {length} chiffres après +{prefix}.")
            if prefix == "229" and not local.startswith("01"):
                raise ValueError("Vérifiez votre numéro de téléphone : un numéro béninois commence par 01.")
            return f"+{prefix}{local}"
    if not 8 <= len(international) <= 15:
        raise ValueError("Ce numéro de téléphone est incomplet ou trop long.")
    return "+" + international
