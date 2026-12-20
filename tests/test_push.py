"""Notifications push : abonnement, envoi aux décideurs, nettoyage des abonnements morts."""
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
import app.db.schema  # noqa: F401  (enregistre tous les modèles)
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.product import Product
from app.models.push_subscription import PushSubscription
from app.routers import pwa_price_requests as prices
from app.routers import pwa_push as api
from app.services import push as push_service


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
    set_current_merchant(db, merchant.id)
    users = {
        "owner": MerchantUser(merchant_id=merchant.id, full_name="Patron", role="OWNER", is_active=True),
        "seller": MerchantUser(merchant_id=merchant.id, full_name="Awa", role="SELLER", is_active=True),
    }
    product = Product(name="Riz", unit="Sac", price=50000, purchase_price=40000, stock=10, initial_stock=10)
    db.add_all([*users.values(), product])
    db.commit()
    yield {"db": db, "merchant": merchant, "product": product, **users}
    db.close()
    engine.dispose()


def login(env, who, role):
    env["db"].info["pwa_user_id"] = env[who].id
    env["db"].info["pwa_role"] = role
    return env["db"]


def sub(env, who, role, endpoint):
    db = login(env, who, role)
    api.subscribe(api.SubscribePayload(endpoint=endpoint, keys=api.Keys(p256dh="p" * 20, auth="a" * 10)), db=db)


def test_cles_absentes_desactivent(env, monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY")
    assert api.get_public_key() == {"enabled": False, "public_key": None}
    with pytest.raises(HTTPException) as exc:
        sub(env, "owner", "OWNER", "https://push.example/1")
    assert exc.value.status_code == 503


def test_abonnement_idempotent_et_desabonnement(env):
    sub(env, "owner", "OWNER", "https://push.example/1")
    sub(env, "owner", "OWNER", "https://push.example/1")
    db = env["db"]
    assert db.query(PushSubscription).count() == 1
    api.unsubscribe(api.UnsubscribePayload(endpoint="https://push.example/1"), db=db)
    assert db.query(PushSubscription).count() == 0


def test_endpoint_http_refuse(env):
    with pytest.raises(HTTPException) as exc:
        sub(env, "owner", "OWNER", "http://push.example/1")
    assert exc.value.status_code == 400


def test_demande_de_prix_notifie_le_patron_pas_le_vendeur(env, monkeypatch):
    sub(env, "owner", "OWNER", "https://push.example/owner")
    sub(env, "seller", "SELLER", "https://push.example/seller")
    sent = []
    monkeypatch.setattr(push_service, "_send_one", lambda s, payload: sent.append((s.endpoint, payload)))
    db = login(env, "seller", "SELLER")
    prices.create_request(
        prices.RequestPayload(product_id=env["product"].id, quantity=1, requested_price=45000, reason="Client fidèle"),
        db=db, _allowed=None,
    )
    assert [e for e, _ in sent] == ["https://push.example/owner"]
    assert "Awa" in sent[0][1]["body"] and "Riz" in sent[0][1]["body"]


def test_abonnement_mort_supprime(env, monkeypatch):
    sub(env, "owner", "OWNER", "https://push.example/gone")

    class Gone(Exception):
        response = type("R", (), {"status_code": 410})()

    def boom(s, payload):
        raise Gone()

    monkeypatch.setattr(push_service, "_send_one", boom)
    n = push_service.notify_deciders(env["db"], env["merchant"].id, {"title": "x"})
    assert n == 0
    assert env["db"].query(PushSubscription).count() == 0


def test_panne_du_push_ne_bloque_pas_la_demande(env, monkeypatch):
    sub(env, "owner", "OWNER", "https://push.example/owner")

    def boom(s, payload):
        raise RuntimeError("réseau")

    monkeypatch.setattr(push_service, "_send_one", boom)
    db = login(env, "seller", "SELLER")
    out = prices.create_request(
        prices.RequestPayload(product_id=env["product"].id, quantity=1, requested_price=45000, reason="Test"),
        db=db, _allowed=None,
    )
    assert out["status"] == "pending"
    assert db.query(PushSubscription).one().failures == 1


def test_envoi_reel_chiffre_et_signe(env, monkeypatch):
    """Vrai pywebpush contre un faux service de push local : chiffrement + signature VAPID."""
    import base64
    import importlib.util
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from pathlib import Path

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    spec = importlib.util.spec_from_file_location(
        "generer_cles_push", Path(__file__).resolve().parents[1] / "deploy" / "generer_cles_push.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    keys = gen.generate()
    monkeypatch.setenv("VAPID_PUBLIC_KEY", keys["VAPID_PUBLIC_KEY"])
    monkeypatch.setenv("VAPID_PRIVATE_KEY", keys["VAPID_PRIVATE_KEY"])

    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received["auth"] = self.headers.get("Authorization", "")
            received["encoding"] = self.headers.get("Content-Encoding")
            received["body"] = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(201)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    device = ec.generate_private_key(ec.SECP256R1())
    p256dh = device.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    sub = PushSubscription(
        merchant_id=env["merchant"].id, user_id=None, role="OWNER",
        endpoint=f"http://127.0.0.1:{server.server_port}/push",
        p256dh=base64.urlsafe_b64encode(p256dh).decode().rstrip("="),
        auth=base64.urlsafe_b64encode(b"0123456789abcdef").decode().rstrip("="),
        created_at=datetime.utcnow(),
    )
    env["db"].add(sub)
    env["db"].commit()
    n = push_service.send_to_subscriptions(env["db"], [sub], {"title": "T", "body": "B"})
    server.shutdown()
    assert n == 1
    assert received["auth"].lower().startswith(("vapid", "webpush"))
    assert received["encoding"] == "aes128gcm"
    assert len(received["body"]) > 40


@pytest.mark.skipif(not __import__("os").getenv("DATABASE_URL"), reason="base de recette requise")
def test_resume_de_cloture_envoye_au_patron(monkeypatch):
    """La clôture de caisse déclenche un push compact au patron, pas à celui qui clôture."""
    from datetime import timedelta, timezone

    from app.db import session as db_session
    from app.models.cash_session import CashSession
    from app.models.shop import Shop

    monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    db = db_session.SessionLocal()
    try:
        shop = db.query(Shop).first()
        now = datetime.now(timezone.utc)
        cs = CashSession(merchant_id=shop.merchant_id, shop_id=shop.id, status="closed",
                         opened_at=now - timedelta(hours=2), closed_at=now, opening_float=1000,
                         expected_cash=1000, counted_cash=900, variance=-100, variance_reason="Monnaie",
                         receipts_cash=0, other_income_cash=0, expenses_cash=0, suppliers_cash=0,
                         refunds_cash=0, review_status="pending")
        db.add(cs)
        db.add_all([
            PushSubscription(merchant_id=shop.merchant_id, user_id=901, role="OWNER", endpoint="https://p.test/o",
                             p256dh="p" * 20, auth="a" * 10, created_at=datetime.utcnow()),
            PushSubscription(merchant_id=shop.merchant_id, user_id=902, role="SELLER", endpoint="https://p.test/s",
                             p256dh="p" * 20, auth="a" * 10, created_at=datetime.utcnow()),
        ])
        db.flush()

        payload = push_service.closing_payload(db, cs)
        assert payload["title"].startswith("Clôture")
        assert "Ventes" in payload["body"] and "Caisse" in payload["body"]

        sent = []
        monkeypatch.setattr(push_service, "_send_one", lambda s, p: sent.append((s.endpoint, p)))
        monkeypatch.setattr(db_session, "SessionLocal", lambda: db)
        monkeypatch.setattr(db, "close", lambda: None)
        monkeypatch.setattr(db, "commit", db.flush)
        push_service.notify_closing(shop.merchant_id, cs.id, exclude_user_id=999)
        assert [e for e, _ in sent] == ["https://p.test/o"]
    finally:
        db.rollback()
        db.close()


def test_payload_rupture_regroupe_les_produits():
    one = push_service.stockout_payload(["Riz"])
    assert one["title"] == "Rupture de stock" and one["body"] == "Riz"
    many = push_service.stockout_payload(["A", "B", "C", "D"])
    assert many["title"] == "4 produits en rupture" and many["body"] == "A, B, C…"
