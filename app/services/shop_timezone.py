"""Explicit shop configuration; existing nullable field and transaction journal."""
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastapi import HTTPException
from app.models.transaction_event import TransactionEvent


def supported_zones():
    # Host-specific entries are not portable IANA shop settings.
    return sorted(available_timezones() - {"localtime", "posixrules"})


def validate_zone(value):
    if not isinstance(value, str) or value not in supported_zones():
        raise HTTPException(422, "Choisissez un fuseau pris en charge par le serveur.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Fuseau indisponible sur le serveur.")
    return value


def configure(db, shop, value, confirmed, previous, actor, country, previous_country):
    value = validate_zone(value)
    if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
        raise HTTPException(422, "Choisissez le pays de cette boutique (code ISO à deux lettres).")
    if confirmed is not True:
        raise HTTPException(422, "Confirmez explicitement le fuseau de cette boutique.")
    # A lost response may safely retry the same value without a second event.
    if shop.business_timezone == value and shop.country_code == country:
        return
    if shop.business_timezone != previous or shop.country_code != previous_country:
        raise HTTPException(409, "Le fuseau a changé. Relisez la configuration avant de confirmer.")
    db.add(TransactionEvent(
        merchant_id=shop.merchant_id, entity_type="shop", entity_id=shop.id,
        event_type="business_timezone_confirmed", amount_signed=None,
        note=json.dumps({"old": shop.business_timezone, "new": value, "actor": actor,
                        "old_country": shop.country_code, "country": country},
                        separators=(",", ":")),
    ))
    shop.business_timezone = value
    shop.country_code = country


def shop_context(shop, country):
    # Merchant metadata is only a suggestion until the shop is confirmed.
    return {"shop_id": shop.id, "name": shop.name, "address": shop.address,
            "country_code": shop.country_code or country,
            "previous_country_code": shop.country_code,
            "business_timezone": shop.business_timezone}
