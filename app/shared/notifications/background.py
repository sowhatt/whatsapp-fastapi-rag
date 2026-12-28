"""Livraison des notifications Online dans le service web (une seule instance suffit).

Actif seulement si ONLINE_NOTIFICATIONS_INTERVAL_SECONDS est défini. Plusieurs instances
restent sûres : le worker verrouille ses lignes (skip_locked) et chaque notification est unique.
"""
from __future__ import annotations

import asyncio
import logging
import os

from app.db.session import SessionLocal

from .worker import materialize_notification_batch

logger = logging.getLogger(__name__)


def interval_seconds() -> float | None:
    raw = (os.getenv("ONLINE_NOTIFICATIONS_INTERVAL_SECONDS") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    return max(2.0, value) if value > 0 else None


def deliver_once(session_factory=SessionLocal, on_new_order=None) -> dict:
    db = session_factory()
    try:
        return materialize_notification_batch(db=db, limit=50, on_new_order=on_new_order)
    finally:
        db.close()


async def run_forever(interval: float, on_new_order=None) -> None:
    while True:
        try:
            await asyncio.to_thread(deliver_once, on_new_order=on_new_order)
        except Exception:  # une panne passagère de la base ne doit pas arrêter la boucle
            logger.exception("Livraison des notifications Online interrompue, nouvel essai.")
        await asyncio.sleep(interval)
