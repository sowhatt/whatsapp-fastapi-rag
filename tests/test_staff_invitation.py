import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import hash_password, require_pwa_merchant
from app.db.session import get_db
from app.models.activation_invitation import ActivationInvitation
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.shop import Shop
from app.models.user_phone import UserPhone
from app.models.user_shop_membership import UserShopMembership
from app.routers.auth import router as auth_router
from app.routers.pwa_staff import router as staff_router

OWNER_PHONE = "+22997005001"
OWNER_PASSWORD = "OwnerPassword123!"


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("PWA_JWT_SECRET", "test-invite-secret-" + "x" * 32)
    monkeypatch.setenv("PWA_JWT_TTL_SECONDS", "3600")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Merchant, MerchantUser, Shop, UserPhone, UserShopMembership, ActivationInvitation):
        model.__table__.create(engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    merchant = Merchant(whatsapp_number=OWNER_PHONE, shop_name="B", country_code="BJ",
                        subscription_status="pilot", plan="pro", password_hash=hash_password(OWNER_PASSWORD))
    db.add(merchant); db.flush()
    shop = Shop(merchant_id=merchant.id, name="B", code="INV", currency_code="XOF", is_active=True)
    db.add(shop); db.flush()
    owner = MerchantUser(merchant_id=merchant.id, full_name="Owner", role="OWNER",
                         password_hash=hash_password(OWNER_PASSWORD), is_active=True)
    db.add(owner); db.flush()
    db.add(UserPhone(merchant_id=merchant.id, user_id=owner.id, shop_id=shop.id, phone_number=OWNER_PHONE,
                     is_primary=True, is_active=True))
    db.add(UserShopMembership(user_id=owner.id, shop_id=shop.id, role="OWNER", is_active=True))
    db.commit()
    merchant_id = merchant.id
    db.close()

    def override():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(staff_router, prefix="/pwa", dependencies=[Depends(require_pwa_merchant)])
    app.dependency_overrides[get_db] = override
    with TestClient(app) as client:
        r = client.post("/auth/login", json={"whatsapp_number": OWNER_PHONE, "password": OWNER_PASSWORD})
        assert r.status_code == 200
        yield {"client": client, "h": {"Authorization": "Bearer " + r.json()["access_token"]},
               "Session": Session, "merchant_id": merchant_id}
    engine.dispose()


def invite(env, phone="+22997005002", role="SELLER", name="Awa"):
    return env["client"].post("/pwa/staff/invitations", headers=env["h"],
                              json={"full_name": name, "phone_number": phone, "role": role})


def test_invitation_then_activation_then_login(env):
    c = env["client"]
    r = invite(env)
    assert r.status_code == 201
    body = r.json()
    assert body["member"]["status"] == "invited" and body["member"]["is_active"] is False
    # Invité : ne peut pas encore se connecter.
    assert c.post("/auth/login", json={"whatsapp_number": "+22997005002", "password": "Secret12345"}).status_code != 200
    act = c.post("/auth/activate", json={"token": body["token"], "password": "Secret12345"})
    assert act.status_code == 200
    login = c.post("/auth/login", json={"whatsapp_number": "+22997005002", "password": "Secret12345"})
    assert login.status_code == 200 and login.json()["merchant"]["role"] == "SELLER"
    rows = c.get("/pwa/staff", headers=env["h"]).json()
    assert {m["full_name"]: m["status"] for m in rows}["Awa"] == "active"
    # Le lien ne sert qu'une fois.
    assert c.post("/auth/activate", json={"token": body["token"], "password": "Another12345"}).status_code == 410


def test_team_limit_counts_pending_and_blocks(env):
    c = env["client"]
    with env["Session"]() as db:
        db.query(Merchant).update({"plan": "starter"}); db.commit()
    r = invite(env)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "team_limit_reached"
    assert c.get("/pwa/staff/limits", headers=env["h"]).json() == {"plan": "starter", "plan_label": "Starter", "limit": 0, "used": 0}
    # Création directe aussi bornée.
    r2 = c.post("/pwa/staff", headers=env["h"], json={"full_name": "X", "phone_number": "+22997005009",
                                                      "password": "Password123!", "role": "SELLER"})
    assert r2.status_code == 409


def test_pro_limit_is_five_and_suspension_frees_a_slot(env):
    c = env["client"]
    ids = []
    for i in range(5):
        r = invite(env, phone=f"+2299700510{i}", name=f"M{i}")
        assert r.status_code == 201
        tok = r.json()["token"]
        assert c.post("/auth/activate", json={"token": tok, "password": "Secret12345"}).status_code == 200
        ids.append(r.json()["member"]["id"])
    assert invite(env, phone="+22997005199").status_code == 409
    assert c.post(f"/pwa/staff/{ids[0]}/suspend", headers=env["h"]).status_code == 200
    assert invite(env, phone="+22997005199").status_code == 201
    # Réactiver alors que l'équipe est de nouveau pleine : refusé.
    assert c.post(f"/pwa/staff/{ids[0]}/reactivate", headers=env["h"]).status_code == 409


def test_reissue_link_revokes_previous_and_duplicate_phone_rejected(env):
    c = env["client"]
    first = invite(env).json()
    assert invite(env).status_code == 409  # même numéro
    again = c.post(f"/pwa/staff/{first['member']['id']}/invitation", headers=env["h"])
    assert again.status_code == 200
    assert c.post("/auth/activate", json={"token": first["token"], "password": "Secret12345"}).status_code == 410
    assert c.post("/auth/activate", json={"token": again.json()["token"], "password": "Secret12345"}).status_code == 200
    # Compte déjà activé : plus de nouveau lien.
    assert c.post(f"/pwa/staff/{first['member']['id']}/invitation", headers=env["h"]).status_code == 409


def test_cannot_reactivate_never_activated_member(env):
    c = env["client"]
    m = invite(env).json()["member"]
    assert c.post(f"/pwa/staff/{m['id']}/reactivate", headers=env["h"]).status_code == 409


def test_member_with_phone_on_other_shop_is_active_not_suspended(env):
    with env["Session"]() as db:
        merchant_id = env["merchant_id"]
        shop_a = db.query(Shop).first()
        shop_b = Shop(merchant_id=merchant_id, name="B2", code="INV2", currency_code="XOF", is_active=True)
        db.add(shop_b); db.flush()
        user = MerchantUser(merchant_id=merchant_id, full_name="Multi", role="MANAGER",
                            password_hash=hash_password("Secret12345"), is_active=True)
        db.add(user); db.flush()
        db.add(UserPhone(merchant_id=merchant_id, user_id=user.id, shop_id=shop_b.id,
                         phone_number="+22997005300", is_primary=True, is_active=True))
        db.add(UserShopMembership(user_id=user.id, shop_id=shop_a.id, role="MANAGER", is_active=True))
        db.commit()
    rows = env["client"].get("/pwa/staff", headers=env["h"]).json()
    multi = next(m for m in rows if m["full_name"] == "Multi")
    assert multi["status"] == "active" and multi["phone_number"] == "+22997005300"
