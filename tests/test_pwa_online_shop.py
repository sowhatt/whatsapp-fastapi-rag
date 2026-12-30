"""« Ma boutique en ligne » : réservé au propriétaire du commerce, éteint sans réglage, adresse contrôlée."""
import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app as full_app
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.shop import Shop
from app.models.user_shop_membership import UserShopMembership
from app.services import online_shop_client

BASE = "https://boutique.example"
LOGIN = BASE + "/merchant/connexion?t=abc&depuis=shop"


class Reply:
    def __init__(self, body, status_code=200):
        self.body, self.status_code = body, status_code

    def json(self):
        return self.body


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("PWA_JWT_SECRET", "s" * 40)
    monkeypatch.setenv("WHATZABI_ONLINE_URL", BASE)
    monkeypatch.setenv("ONLINE_SHOP_BRIDGE_KEY", "k" * 40)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine)
    db = make()
    merchant = Merchant(whatsapp_number="22990", shop_name="Chez Awa")
    db.add(merchant); db.flush()
    shop = Shop(merchant_id=merchant.id, name="Centre", code="C", is_active=True)
    db.add(shop); db.flush()

    def headers(role, membership=None):
        user = MerchantUser(merchant_id=merchant.id, full_name=role, role=role)
        db.add(user); db.flush()
        db.add(UserShopMembership(user_id=user.id, shop_id=shop.id, role=membership or role, is_active=True))
        db.commit()
        return {"Authorization": "Bearer " + create_access_token(merchant, user_id=user.id, shop_id=shop.id, role=role)}

    def session():
        current = make()
        try:
            yield current
        finally:
            current.close()

    calls = []
    replies = {"status": Reply({"exists": False, "is_active": False, "display_name": "Chez Awa", "public_url": BASE + "/shop/chez-awa"}),
               "access": Reply({"login_url": LOGIN})}

    def post(url, **kwargs):
        calls.append((url, kwargs))
        reply = replies[url.rsplit("/", 1)[1]]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(online_shop_client.requests, "post", post)
    full_app.dependency_overrides[get_db] = session
    yield TestClient(full_app), headers, calls, replies, merchant.id
    full_app.dependency_overrides.clear(); db.close()


def test_le_proprietaire_consulte_puis_ouvre(env):
    client, headers, calls, _, merchant_id = env
    owner = headers("OWNER")
    seen = client.get("/pwa/online-shop", headers=owner)
    assert seen.json()["available"] is True and seen.json()["exists"] is False
    opened = client.post("/pwa/online-shop/access", headers=owner, json={"create": True})
    assert opened.json() == {"login_url": LOGIN} and opened.headers["cache-control"] == "no-store"
    url, sent = calls[-1]
    assert url == BASE + "/shop-bridge/access" and sent["json"] == {"merchant_id": merchant_id, "create": True}
    assert sent["allow_redirects"] is False and sent["headers"] == {"X-Shop-Bridge-Key": "k" * 40}


@pytest.mark.parametrize("role,membership", [("MANAGER", None), ("SELLER", None), ("STOCK_MANAGER", None),
                                             ("ACCOUNTANT", None), ("SELLER", "OWNER"), ("OWNER", "SELLER")])
def test_les_autres_roles_n_y_ont_pas_acces(env, role, membership):
    client, headers, calls, _, _ = env
    other = headers(role, membership)
    assert client.get("/pwa/online-shop", headers=other).json()["available"] is False
    assert client.post("/pwa/online-shop/access", headers=other, json={"create": True}).status_code == 403
    assert calls == []


def test_sans_connexion_ou_avec_un_autre_commerce_dans_la_demande(env):
    client, headers, calls, _, _ = env
    assert client.get("/pwa/online-shop").status_code == 401
    assert client.post("/pwa/online-shop/access", json={}).status_code == 401
    assert client.post("/pwa/online-shop/access", headers=headers("OWNER"), json={"merchant_id": 7}).status_code == 422
    assert calls == []


@pytest.mark.parametrize("name,value", [("WHATZABI_ONLINE_URL", ""), ("WHATZABI_ONLINE_URL", "http://autre.example"),
                                        ("ONLINE_SHOP_BRIDGE_KEY", ""), ("ONLINE_SHOP_BRIDGE_KEY", "courte")])
def test_eteint_sans_reglage(env, monkeypatch, name, value):
    client, headers, calls, _, _ = env
    monkeypatch.setenv(name, value)
    owner = headers("OWNER")
    assert client.get("/pwa/online-shop", headers=owner).json()["available"] is False
    assert client.post("/pwa/online-shop/access", headers=owner, json={}).status_code == 404
    assert calls == []


@pytest.mark.parametrize("reply,expected", [
    (requests.ConnectionError("x"), 503), (Reply({}, 500), 503), (Reply({}, 403), 503), (Reply({}, 409), 409),
    (Reply({"login_url": "https://pirate.example/merchant/connexion?t=a"}), 503),
    (Reply({"login_url": BASE + ".pirate.example/merchant/connexion?t=a"}), 503), (Reply([]), 503)])
def test_reponses_inattendues(env, reply, expected):
    client, headers, _, replies, _ = env
    replies["access"] = reply
    response = client.post("/pwa/online-shop/access", headers=headers("OWNER"), json={})
    assert response.status_code == expected and "pirate" not in response.text
