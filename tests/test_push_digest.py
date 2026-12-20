"""Bilan quotidien de 19h : contenu, fuseau, anti-doublon, envoi même sans vente."""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
import app.db.schema  # noqa: F401
from app.models.financial_entry import FinancialEntry
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.push_daily_digest import PushDailyDigest
from app.models.push_subscription import PushSubscription
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from app.services import push as push_service
from app.services import push_digest as digest


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number="22997007003", subscription_status="pilot")
    db.add(merchant)
    db.commit()
    shop = Shop(merchant_id=merchant.id, name="Chez Awa", code="A", business_timezone="Africa/Porto-Novo")
    riz = Product(merchant_id=merchant.id, name="Riz", unit="Sac", price=50000, purchase_price=40000, stock=0, initial_stock=10)
    huile = Product(merchant_id=merchant.id, name="Huile", unit="L", price=1000, purchase_price=800, stock=5, initial_stock=5)
    db.add_all([shop, riz, huile])
    db.add(PushSubscription(merchant_id=merchant.id, user_id=1, role="OWNER", endpoint="https://p.example/1",
                            p256dh="p" * 20, auth="a" * 10, created_at=datetime.utcnow()))
    db.commit()
    sent = []
    monkeypatch.setattr(push_service, "_send_one", lambda sub, payload: sent.append(payload))
    yield {"db": db, "merchant": merchant, "shop": shop, "riz": riz, "sent": sent}
    db.close()
    engine.dispose()


def add_activity(env, when):
    db, shop = env["db"], env["shop"]
    sale = Sale(merchant_id=env["merchant"].id, status="completed", total_amount=60000, created_at=when)
    exp = FinancialEntry(merchant_id=env["merchant"].id, entry_type="expense", amount=2500, label="Transport", created_at=when)
    db.add_all([sale, exp])
    db.commit()
    db.add_all([
        ShopOperation(merchant_id=env["merchant"].id, shop_id=shop.id, entity_type="sale", entity_id=sale.id),
        ShopOperation(merchant_id=env["merchant"].id, shop_id=shop.id, entity_type="financial_entry", entity_id=exp.id),
        StockMovement(merchant_id=env["merchant"].id, product_id=env["riz"].id, movement_type="sale_out", quantity=-3,
                      reference_type="sale", reference_id=sale.id, created_at=when),
    ])
    db.commit()


def test_contenu_du_bilan(env):
    add_activity(env, datetime(2026, 12, 1, 14, 0))  # 15h locale (UTC+1)
    payload = digest.build_digest(env["db"], env["shop"], date(2026, 12, 1))
    assert payload["title"] == "Bilan du jour — Chez Awa"
    clean = lambda t: t.replace("\u202f", " ")  # noqa: E731
    # notification : 2 lignes courtes
    body = clean(payload["body"])
    assert body.count("\n") == 1 and all(len(line) < 60 for line in body.split("\n"))
    assert "CA 60 000" in body and "1 vente" in body and "Ruptures : 1" in body
    # détail complet affiché au clic
    detail = {l["label"]: clean(l["value"]) for l in payload["lines"]}
    assert detail["Chiffre d'affaires"].startswith("60 000") and detail["Nombre de ventes"] == "1"
    assert detail["Dépenses"].startswith("2 500") and "3 sorti(s)" in detail["Stock en mouvement"]
    assert detail["Ruptures"] == "1 (Riz)"
    assert payload["url"].endswith("open=digest") and payload["view"] == "digest"


def test_jour_local_exclut_la_veille(env):
    add_activity(env, datetime(2026, 11, 30, 22, 30))  # 23h30 locale la veille
    payload = digest.build_digest(env["db"], env["shop"], date(2026, 12, 1))
    assert "0 vente" in payload["body"] and "CA 0" in payload["body"]


def test_envoye_a_19h_locale_meme_sans_vente_et_une_seule_fois(env):
    # 18h59 locale = 17h59 UTC : trop tôt
    assert digest.run_once(env["db"], datetime(2026, 12, 1, 17, 59, tzinfo=timezone.utc)) == 0
    assert env["sent"] == []
    # 19h00 locale = 18h00 UTC : envoi, sans aucune vente
    assert digest.run_once(env["db"], datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)) == 1
    assert len(env["sent"]) == 1 and "0 vente" in env["sent"][0]["body"]
    assert "lines" not in env["sent"][0]
    # minute suivante, redémarrage : pas de doublon
    assert digest.run_once(env["db"], datetime(2026, 12, 1, 18, 1, tzinfo=timezone.utc)) == 0
    assert len(env["sent"]) == 1
    assert env["db"].query(PushDailyDigest).one().sent_count == 1
    # le lendemain : nouvel envoi
    assert digest.run_once(env["db"], datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)) == 1


def test_rattrapage_apres_redemarrage_puis_silence_la_nuit(env):
    assert digest.run_once(env["db"], datetime(2026, 12, 1, 20, 30, tzinfo=timezone.utc)) == 1  # 21h30 locale
    assert digest.run_once(env["db"], datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)) == 0    # 01h locale


def test_sans_cles_rien_ne_part(env, monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY")
    assert digest.run_once(env["db"], datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)) == 0
    assert digest.start_scheduler() is False
