"""Envoi automatique du résumé de clôture au propriétaire (modèle WhatsApp approuvé).

Le texte est fabriqué par le serveur à partir des chiffres enregistrés : le vendeur ne peut
ni le lire avant l'envoi ni le modifier. Un seul envoi par session de caisse (contrainte unique).
"""
import logging
import os
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.cash_session import CashSession
from app.models.closing_notification import ClosingNotification
from app.models.shop import Shop
from app.services.daily_closing import build_closing
from app.services.whatsapp_sender import WhatsAppNotConfigured, send_whatsapp_template_message

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def auto_send_enabled(db: Session, shop_id: int) -> bool:
    return bool(db.query(Shop.closing_whatsapp_enabled).filter(Shop.id == shop_id).scalar())


def queue_closing_notification(db: Session, session: CashSession) -> int | None:
    """Crée la ligne de journal (dans la transaction de fermeture). Renvoie son id, ou None si désactivé."""
    if not auto_send_enabled(db, session.shop_id):
        return None
    closing = build_closing(db, session)
    status, error = "pending", None
    if not closing["recipient"]:
        status, error = "skipped", "Numéro WhatsApp du propriétaire invalide."
    row = ClosingNotification(
        merchant_id=session.merchant_id, shop_id=session.shop_id, cash_session_id=session.id,
        recipient=closing["recipient"], status=status, message_text=closing["message"],
        last_error=error, created_at=_now(),
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return None  # déjà journalisé : jamais deux envois pour la même session
    return row.id if status == "pending" else None


def deliver(notification_id: int) -> None:
    """Envoi réel, hors de la requête du vendeur (tâche d'arrière-plan). Ne lève jamais."""
    db = SessionLocal()
    try:
        row = db.query(ClosingNotification).filter(ClosingNotification.id == notification_id).with_for_update().first()
        if row is None or row.status not in ("pending", "failed", "not_configured"):
            return
        session = db.query(CashSession).filter(CashSession.id == row.cash_session_id).first()
        closing = build_closing(db, session)
        row.attempts += 1
        try:
            result = send_whatsapp_template_message(
                row.recipient or "",
                os.getenv("WHATSAPP_CLOSING_TEMPLATE", "").strip(),
                os.getenv("WHATSAPP_CLOSING_TEMPLATE_LANG", "fr").strip() or "fr",
                closing["template_params"],
            )
            row.status = "sent"
            row.sent_at = _now()
            row.last_error = None
            row.provider_message_id = (((result or {}).get("messages") or [{}])[0].get("id") or "")[:120] or None
        except WhatsAppNotConfigured:
            row.status = "not_configured"
            row.last_error = "Configuration WhatsApp incomplète sur le serveur."
            logger.warning("closing_notification_not_sent reason=configuration_missing")
        except Exception as exc:  # message Meta tronqué, jamais de jeton
            row.status = "failed"
            row.last_error = str(exc)[:300]
            logger.warning("closing_notification_failed attempts=%s", row.attempts)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("closing_notification_error id=%s", notification_id)
    finally:
        db.close()
