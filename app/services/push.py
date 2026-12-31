"""Notifications push (Web Push / VAPID). Envoi « au mieux » : ne bloque jamais l'action métier."""
import json
import logging
import os
import threading
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.models.push_subscription import PushSubscription

log = logging.getLogger("whatzabi.push")
MAX_FAILURES = 5


def public_key() -> str | None:
    return (os.getenv("VAPID_PUBLIC_KEY") or "").strip() or None


def _private_key() -> str | None:
    return (os.getenv("VAPID_PRIVATE_KEY") or "").strip().replace("\\n", "\n") or None


def enabled() -> bool:
    return bool(public_key() and _private_key())


def _send_one(sub: PushSubscription, payload: dict):
    from pywebpush import webpush  # import tardif : le module reste optionnel au démarrage

    webpush(
        subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
        data=json.dumps(payload),
        vapid_private_key=_private_key(),
        vapid_claims={"sub": os.getenv("VAPID_SUBJECT") or "mailto:contact@whatzabi.com"},
        ttl=3600,
        timeout=5,
    )


def send_to_subscriptions(db: Session, subs: list[PushSubscription], payload: dict) -> int:
    """Envoie à chaque abonnement ; supprime ceux que le service de push déclare disparus."""
    if not enabled():
        return 0
    sent = 0
    for sub in subs:
        try:
            _send_one(sub, payload)
            sub.failures = 0
            sub.last_success_at = datetime.utcnow()
            sent += 1
        except Exception as exc:  # noqa: BLE001 - jamais bloquant
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410) or (sub.failures or 0) + 1 >= MAX_FAILURES:
                db.delete(sub)
            else:
                sub.failures = (sub.failures or 0) + 1
            log.warning("push échec sub=%s status=%s", sub.id, status)
    try:
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return sent


def notify_deciders(db: Session, merchant_id: int, payload: dict, exclude_user_id: int | None = None) -> int:
    """Notifie les propriétaires et gérants du commerçant (ceux qui peuvent valider un prix)."""
    if not enabled():
        return 0
    try:
        subs = (
            db.query(PushSubscription)
            .filter(PushSubscription.merchant_id == merchant_id,
                    PushSubscription.role.in_(("OWNER", "MANAGER")))
            .all()
        )
        subs = [s for s in subs if exclude_user_id is None or s.user_id != exclude_user_id]
        return send_to_subscriptions(db, subs, payload)
    except Exception:  # noqa: BLE001
        log.exception("notify_deciders")
        return 0


def closing_payload(db: Session, session) -> dict:
    """Résumé de clôture compact, lisible en une notification."""
    from app.services.daily_closing import build_closing

    data = build_closing(db, session)
    shop, day, sales, _expected, _counted, variance, receivable, outages = data["template_params"]
    parts = [f"Ventes : {sales}", f"Caisse : {variance}"]
    if receivable != "rien":
        parts.append(f"À recevoir : {receivable}")
    if outages != "aucune":
        parts.append(outages.capitalize())
    return {
        "title": f"Clôture — {shop}",
        "body": " · ".join(parts),
        "url": "/auth/app",
        "tag": f"closing-{session.id}",
    }


def notify_closing(merchant_id: int, session_id: int, exclude_user_id: int | None = None) -> None:
    """Tâche d'arrière-plan : n'échoue jamais, n'attend jamais la fermeture de caisse."""
    if not enabled():
        return
    from app.db.session import SessionLocal
    from app.models.cash_session import CashSession

    db = SessionLocal()
    try:
        session = db.query(CashSession).filter(CashSession.id == session_id).first()
        if session is None:
            return
        notify_deciders(db, merchant_id, closing_payload(db, session), exclude_user_id=exclude_user_id)
    except Exception:  # noqa: BLE001
        log.exception("notify_closing")
    finally:
        db.close()


def _spawn(fn) -> None:
    threading.Thread(target=fn, daemon=True).start()


def notify_background(merchant_id: int, payload: dict, exclude_user_id: int | None = None) -> None:
    """Envoi aux propriétaires/gérants hors de la requête : une vente n'attend jamais le push."""
    if not enabled():
        return

    def job():
        from app.db.session import SessionLocal

        db = SessionLocal()
        try:
            notify_deciders(db, merchant_id, payload, exclude_user_id=exclude_user_id)
        except Exception:  # noqa: BLE001
            log.exception("notify_background")
        finally:
            db.close()

    _spawn(job)


def notify_followers(quote_id: int, payload: dict) -> None:
    """Prévient, hors de la requête, les téléphones qui suivent cette commande."""
    if not enabled():
        return

    def job():
        from app.db.session import SessionLocal
        from app.models.service_desk import QuoteFollower

        db = SessionLocal()
        try:
            send_to_subscriptions(db, db.query(QuoteFollower).filter(QuoteFollower.quote_id == quote_id).all(), payload)
        except Exception:  # noqa: BLE001
            log.exception("notify_followers")
        finally:
            db.close()

    _spawn(job)


# Services de notification des navigateurs. L'adresse vient d'un visiteur sans compte : on n'en contacte pas d'autre.
_PUSH_HOSTS = ("fcm.googleapis.com", ".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")


def known_endpoint(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        plain = parts.scheme == "https" and parts.port is None and parts.username is None and parts.password is None
    except ValueError:
        return False
    return plain and any(host == h or (h.startswith(".") and host.endswith(h)) for h in _PUSH_HOSTS)


def actor_name(db: Session, user_id: int | None) -> str:
    if user_id is None:
        return "Le propriétaire"
    from app.models.merchant_user import MerchantUser

    user = db.query(MerchantUser).filter(MerchantUser.id == user_id).first()
    return (user.full_name if user and user.full_name else "Un employé")


def stockout_payload(names: list[str]) -> dict:
    shown = ", ".join(names[:3]) + ("…" if len(names) > 3 else "")
    count = len(names)
    return {
        "title": "Rupture de stock" if count == 1 else f"{count} produits en rupture",
        "body": shown,
        "url": "/auth/app",
        "tag": "stockout",
    }
