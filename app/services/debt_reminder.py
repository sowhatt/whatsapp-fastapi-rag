"""Relance manuelle des créances par WhatsApp (lien wa.me, envoi par le commerçant)."""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import quote

COUNTRY_DIAL = {
    "BJ": "229",
    "DZ": "213",
    "BF": "226",
    "BI": "257",
    "CM": "237",
    "CF": "236",
    "KM": "269",
    "CG": "242",
    "CI": "225",
    "DJ": "253",
    "GA": "241",
    "GN": "224",
    "GQ": "240",
    "MG": "261",
    "ML": "223",
    "MA": "212",
    "MU": "230",
    "MR": "222",
    "NE": "227",
    "CD": "243",
    "RW": "250",
    "SN": "221",
    "SC": "248",
    "TD": "235",
    "TG": "228",
    "TN": "216",
    "FR": "33",
}
# Indicatifs dont les numéros nationaux commencent par un 0 à retirer en format international.
TRUNK_ZERO_DIALS = {"33", "212", "213", "243", "250", "261"}
CURRENCY_LABEL = {"XOF": "FCFA", "XAF": "FCFA", "EUR": "€", "USD": "$", "NGN": "₦", "CNY": "¥"}
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
          "août", "septembre", "octobre", "novembre", "décembre")


def whatsapp_number(phone: str | None, country_code: str | None = "BJ") -> str | None:
    """Numéro international sans « + » pour wa.me, ou None s'il est inutilisable."""
    digits = re.sub(r"\D", "", phone or "")
    if (phone or "").strip().startswith("+"):
        return digits if len(digits) >= 8 else None
    if digits.startswith("00"):
        return digits[2:] if len(digits) > 10 else None
    dial = COUNTRY_DIAL.get((country_code or "BJ").upper(), "229")
    if digits.startswith(dial) and len(digits) > len(dial) + 7:
        return digits
    if dial in TRUNK_ZERO_DIALS and digits.startswith("0"):
        digits = digits[1:]
    return dial + digits if len(digits) >= 8 else None


def money(amount: int | None, currency: str | None) -> str:
    value = f"{int(amount or 0):,}".replace(",", " ")
    return f"{value} {CURRENCY_LABEL.get((currency or 'XOF').upper(), currency or 'FCFA')}"


def fr_date(d: date | None) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else ""


def reminder_message(*, customer_name: str | None, shop_name: str | None, sale_date: date | None,
                     remaining: int, currency: str | None, due_date: date | None,
                     today: date) -> str:
    hello = f"Bonjour {customer_name.strip()}," if (customer_name or "").strip() else "Bonjour,"
    amount = money(remaining, currency)
    if due_date and due_date < today:
        when = f"était à régler le {fr_date(due_date)}"
    elif due_date and due_date == today:
        when = "est à régler aujourd’hui"
    elif due_date:
        when = f"est à régler le {fr_date(due_date)}"
    else:
        when = "reste à régler"
    shop = (shop_name or "").strip() or "notre boutique"
    # Jamais de numéro de vente interne dans un message destiné au client.
    purchase = f"votre achat du {fr_date(sale_date)}" if sale_date else "votre achat"
    return (f"{hello}\n\nPetit rappel de {shop} : il reste {amount} sur {purchase}, "
            f"qui {when}.\n\nVous pouvez passer en boutique ou payer par Mobile Money. Merci !")


def whatsapp_url(number: str | None, message: str) -> str:
    return f"https://wa.me/{number or ''}?text={quote(message)}"
