"""Alerte du commerçant : une réservation ou une demande de devis vient d'arriver de sa page en ligne.

Whatzabi Online écrit la demande dans la base commune ; ce fil la voit en quelques secondes et prévient les
téléphones abonnés dans Whatzabi. Chaque demande est prise une seule fois, même avec plusieurs serveurs.
"""
import logging
import os
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.service_desk import Appointment, Quote
from app.services import push, service_desk as desk

log = logging.getLogger("whatzabi.push.requests")
# Après un arrêt prolongé, une vieille demande reste à l'écran mais ne sonne plus.
MAX_AGE = timedelta(hours=1)
INTERVAL_SECONDS = 10


def _appointment_payload(db: Session, a: Appointment) -> dict:
    what = db.query(Product.name).filter(Product.id == a.product_id).scalar() if a.product_id else None
    when = f"{desk.long_day(a.starts_at.date())} à {a.starts_at:%H:%M}"
    return {"title": "Nouvelle réservation", "body": f"{a.customer_name} : {what or a.kind}, {when}. À confirmer.",
            "url": "/auth/metiers?open=agenda", "tab": "agenda", "tag": f"appointment-{a.id}"}


def _quote_payload(_db: Session, q: Quote) -> dict:
    return {"title": "Demande de devis", "body": f"{q.customer_name}. {q.notes or ''}".strip()[:180],
            "url": "/auth/metiers?open=quotes", "tab": "quotes", "tag": f"quote-request-{q.id}"}


def run_once(db: Session) -> int:
    """Prévient des demandes pas encore signalées. Renvoie leur nombre."""
    if not push.enabled():
        return 0
    now, waiting = datetime.utcnow(), []
    for model, write in ((Appointment, _appointment_payload), (Quote, _quote_payload)):
        rows = (db.query(model).filter(model.alerted_at.is_(None), model.source == "online",
                                       model.created_at >= now - MAX_AGE)
                .order_by(model.id).limit(50).with_for_update(skip_locked=True).all())
        for row in rows:
            row.alerted_at = now
            if row.status == "requested":
                waiting.append((row.merchant_id, write(db, row)))
    # Marquées avant l'envoi : une panne du service de notification ne fait pas sonner en boucle.
    db.commit()
    for merchant_id, payload in waiting:
        push.notify_deciders(db, merchant_id, payload)
    return len(waiting)


def _loop() -> None:
    from app.db.session import SessionLocal

    while True:
        db = SessionLocal()
        try:
            run_once(db)
        except Exception:  # noqa: BLE001
            log.exception("alerte des demandes en ligne")
        finally:
            db.close()
        time.sleep(INTERVAL_SECONDS)


def start() -> bool:
    """Lance le fil. Désactivable avec WHATZABI_REQUEST_ALERTS=0 ; sans clés de notification, il ne démarre pas."""
    if os.getenv("WHATZABI_REQUEST_ALERTS", "1") == "0" or not push.enabled():
        return False
    threading.Thread(target=_loop, daemon=True, name="request-alerts").start()
    return True
