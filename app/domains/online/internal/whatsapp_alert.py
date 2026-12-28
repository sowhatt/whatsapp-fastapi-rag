"""Alerte WhatsApp au commerçant pour chaque nouvelle commande, en plus de la notification de l'appli.

Éteinte par défaut : rien ne part tant que WHATSAPP_ALERTS_ENABLED=true et les réglages ci-dessous ne sont pas tous là.

    WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID   compte WhatsApp de Whatzabi
    WHATSAPP_ALERT_TEMPLATE                           nom du modèle approuvé par Meta (voir docs/online/ALERTE_WHATSAPP.md)
    WHATSAPP_ALERTS_DAILY_MAX                         plafond par boutique et par jour (100 par défaut)

Chaque message est payant. Il ne part que si le commerçant l'a demandé lui-même dans son espace, et une seule
fois par commande : en cas de doute (délai dépassé), on ne renvoie pas, la notification de l'appli suffit.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

import requests
from sqlalchemy.orm import Session

from app.domains.core.public.stock import business_day_start
from app.domains.online.internal.models import OnlineStore
from app.domains.online.internal.store_settings import normalize_whatsapp
from app.shared.notifications.model import OnlineNotification
from app.shared.tenancy.rls import apply_rls_bypass

logger = logging.getLogger(__name__)
REQUIRED = ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ALERT_TEMPLATE")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def alerts_enabled() -> bool:
    return _env("WHATSAPP_ALERTS_ENABLED").lower() == "true" and all(_env(name) for name in REQUIRED)


def daily_max() -> int:
    raw = _env("WHATSAPP_ALERTS_DAILY_MAX")
    return int(raw) if raw.isdigit() else 100


def alert_settings(store: OnlineStore) -> dict:
    return {"available": alerts_enabled(), "active": store.alert_whatsapp is not None,
            "phone": store.alert_whatsapp or store.contact_whatsapp or ""}


def update_alert_settings(*, store: OnlineStore, active: bool, phone: str | None, db: Session) -> dict:
    if active:
        number = normalize_whatsapp(phone, country_code=store.country_code or "BJ")
        if number is None:
            raise ValueError("Écrivez le numéro WhatsApp qui recevra les commandes.")
        if number != store.alert_whatsapp:
            store.alert_whatsapp, store.alert_whatsapp_since = number, datetime.utcnow()  # date de l'accord
    else:
        store.alert_whatsapp = store.alert_whatsapp_since = None
    db.commit()
    return alert_settings(store)


def _post(*, to: str, parameters: list[str]) -> str | None:
    response = requests.post(
        f"https://graph.facebook.com/{_env('WHATSAPP_GRAPH_API_VERSION', 'v23.0')}/{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages",
        headers={"Authorization": f"Bearer {_env('WHATSAPP_ACCESS_TOKEN')}"},
        json={"messaging_product": "whatsapp", "recipient_type": "individual", "to": to.lstrip("+"), "type": "template",
              "template": {"name": _env("WHATSAPP_ALERT_TEMPLATE"), "language": {"code": _env("WHATSAPP_ALERT_LANGUAGE", "fr")},
                           "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in parameters]}]}},
        timeout=10)
    if not response.ok:
        try:
            code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = ""
        raise RuntimeError(f"HTTP {response.status_code} code {code}")
    return ((response.json().get("messages") or [{}])[0]).get("id")


def send_new_order_alert(*, db: Session, notification: OnlineNotification, context: dict, sender=_post) -> bool:
    """Envoie l'alerte de cette commande si tout l'autorise. Ne contient jamais le nom ni le numéro de l'acheteur."""
    if not alerts_enabled() or notification.recipient_role != "merchant" or notification.whatsapp_sent_at is not None:
        return False
    if context.get("stage") != "created" or not context.get("reference"):
        return False
    store = db.query(OnlineStore).filter(
        OnlineStore.merchant_id == notification.merchant_id, OnlineStore.is_active.is_(True)).with_for_update().first()
    if store is None or store.alert_whatsapp is None:
        return False
    sent_today = db.query(OnlineNotification).filter(
        OnlineNotification.merchant_id == notification.merchant_id,
        OnlineNotification.whatsapp_sent_at >= business_day_start()).count()
    if sent_today >= daily_max():
        logger.warning("Alerte WhatsApp non envoyée : plafond du jour atteint pour la boutique %s", store.id)
        return False
    to = store.alert_whatsapp
    amount = f"{int(context.get('total_amount') or 0):,}".replace(",", " ")
    currency = "FCFA" if context.get("currency") == "XOF" else str(context.get("currency") or "")
    parameters = [str(context["reference"]), " ".join(store.display_name.split()), f"{amount} {currency}".strip(),
                  "livraison" if context.get("delivery_mode") == "delivery" else "retrait en boutique"]
    # Marquée AVANT l'envoi : un arrêt au mauvais moment fait perdre une alerte, jamais payer deux fois.
    notification.whatsapp_sent_at = datetime.utcnow()
    db.commit()
    try:
        message_id = sender(to=to, parameters=parameters)
    except Exception as exc:  # noqa: BLE001
        detail = str(exc) if isinstance(exc, RuntimeError) else ""
        logger.warning("Alerte WhatsApp non envoyée : %s %s", type(exc).__name__, detail)
        return False
    apply_rls_bypass(db, enabled=True)
    notification.whatsapp_message_id = (message_id or "")[:200] or None
    db.commit()
    logger.info("Alerte WhatsApp acceptée par Meta")
    return True
