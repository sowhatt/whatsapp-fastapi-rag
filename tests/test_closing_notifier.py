"""Envoi automatique de la clôture : modèle WhatsApp, une seule fois, jamais de jeton dans le journal."""
import os
from datetime import datetime, timedelta, timezone

import pytest

import app.db.schema  # noqa: F401  (enregistre tous les modèles)

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="base de recette requise")


def _make_session(db):
    from app.models.cash_session import CashSession
    from app.models.merchant import Merchant
    from app.models.shop import Shop

    shop = db.query(Shop).first()
    merchant = db.query(Merchant).filter(Merchant.id == shop.merchant_id).first()
    now = datetime.now(timezone.utc)
    s = CashSession(merchant_id=merchant.id, shop_id=shop.id, status="closed", opened_at=now - timedelta(hours=2),
                    closed_at=now, opening_float=1000, expected_cash=1000, counted_cash=900, variance=-100,
                    variance_reason="Monnaie rendue", receipts_cash=0, other_income_cash=0, expenses_cash=0,
                    suppliers_cash=0, refunds_cash=0, review_status="pending")
    db.add(s)
    db.flush()
    return s


def test_template_params_are_single_line_and_deliver_marks_sent(monkeypatch):
    from app.db.session import SessionLocal
    from app.models.closing_notification import ClosingNotification
    from app.models.shop import Shop
    from app.services import closing_notifier
    from app.services.daily_closing import build_closing

    db = SessionLocal()
    try:
        s = _make_session(db)
        shop = db.query(Shop).filter(Shop.id == s.shop_id).first()
        shop.closing_whatsapp_enabled = True
        db.flush()
        params = build_closing(db, s)["template_params"]
        assert len(params) == 8
        assert all("\n" not in p and " " not in p and p.strip() for p in params)

        nid = closing_notifier.queue_closing_notification(db, s)
        assert nid
        assert closing_notifier.queue_closing_notification(db, s) is None  # jamais deux envois
        db.commit()

        sent = {}

        def fake_send(to, template, language, parameters):
            sent.update(to=to, template=template, language=language, parameters=parameters)
            return {"messages": [{"id": "wamid.TEST"}]}

        monkeypatch.setattr(closing_notifier, "send_whatsapp_template_message", fake_send)
        monkeypatch.setenv("WHATSAPP_CLOSING_TEMPLATE", "cloture_caisse")
        closing_notifier.deliver(nid)

        row = SessionLocal().query(ClosingNotification).filter(ClosingNotification.id == nid).one()
        assert row.status == "sent" and row.provider_message_id == "wamid.TEST" and row.attempts == 1
        assert sent["template"] == "cloture_caisse" and sent["language"] == "fr" and len(sent["parameters"]) == 8
        closing_notifier.deliver(nid)  # déjà envoyé : aucun nouvel appel
        assert SessionLocal().query(ClosingNotification).filter(ClosingNotification.id == nid).one().attempts == 1
    finally:
        db.query(ClosingNotification).delete()
        db.rollback()
        db.close()
