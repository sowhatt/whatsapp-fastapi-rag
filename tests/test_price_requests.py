"""Demandes de prix : le vendeur demande, le gérant/propriétaire valide, usage unique."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.price_request import PriceRequest
from app.models.product import Product
from app.models.sale_item import SaleItem
from app.routers import pwa_price_requests as api
from app.routers.pwa_price_changes import list_price_changes
from app.routers.sales import create_sale
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services.price_requests import now


@pytest.fixture()
def env():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number="22997007002", subscription_status="pilot")
    db.add(merchant)
    db.commit()
    set_current_merchant(db, merchant.id)
    users = {
        "owner": MerchantUser(merchant_id=merchant.id, full_name="Patron", role="OWNER", is_active=True),
        "manager": MerchantUser(merchant_id=merchant.id, full_name="Koffi", role="MANAGER", is_active=True),
        "seller": MerchantUser(merchant_id=merchant.id, full_name="Awa", role="SELLER", is_active=True),
        "seller2": MerchantUser(merchant_id=merchant.id, full_name="Binta", role="SELLER", is_active=True),
    }
    product = Product(name="Riz", unit="Sac", price=50000, purchase_price=40000, stock=100, initial_stock=100)
    other = Product(name="Huile", unit="L", price=1000, purchase_price=800, stock=100, initial_stock=100)
    db.add_all([*users.values(), product, other])
    db.commit()
    yield {"db": db, "product": product, "other": other, **users}
    db.close()
    engine.dispose()


ROLES = {"owner": "OWNER", "manager": "MANAGER", "seller": "SELLER", "seller2": "SELLER"}


def as_user(env, who):
    env["db"].info["pwa_user_id"] = env[who].id
    env["db"].info["pwa_role"] = ROLES[who]
    return env["db"]


def ask(env, who="seller", price=45000, quantity=2, reason="Client fidèle", product=None):
    db = as_user(env, who)
    return api.create_request(
        api.RequestPayload(product_id=(product or env["product"]).id, quantity=quantity,
                           requested_price=price, reason=reason), db=db, _allowed=None)


def sell(env, who, price, quantity, request_id=None, product=None):
    db = as_user(env, who)
    p = product or env["product"]
    item = SaleItemCreate(product_id=p.id, quantity=quantity, unit_price=price, price_request_id=request_id)
    return create_sale(SaleCreate(items=[item], paid_amount=price * quantity), db=db, _allowed=None)


def decide(env, request_id, who="manager", approve=True):
    db = as_user(env, who)
    fn = api.approve if approve else api.reject
    return fn(request_id, None, db=db, _allowed=None)


def test_le_flux_complet_demande_accord_vente_trace(env):
    req = ask(env)
    assert req["status"] == "pending" and req["catalog_price"] == 50000
    done = decide(env, req["id"])
    assert done["status"] == "approved" and done["decided_by"] == "Koffi"
    sell(env, "seller", 45000, 2, req["id"])
    item = env["db"].query(SaleItem).order_by(SaleItem.id.desc()).first()
    assert (item.catalog_price_snapshot, item.unit_price) == (50000, 45000)
    assert item.price_changed_by_user_id == env["seller"].id
    assert item.price_approved_by_user_id == env["manager"].id
    assert item.price_change_reason == "Client fidèle"
    report = list_price_changes(days=30, db=env["db"], _allowed=None)
    assert report["items"][0]["approved_by"] == "Koffi"


def test_l_accord_ne_sert_qu_une_fois(env):
    req = ask(env)
    decide(env, req["id"])
    sell(env, "seller", 45000, 2, req["id"])
    with pytest.raises(HTTPException) as again:
        sell(env, "seller", 45000, 2, req["id"])
    assert again.value.status_code == 403 and "déjà servi" in again.value.detail


def test_sans_accord_ou_accord_en_attente_la_vente_est_refusee(env):
    with pytest.raises(HTTPException) as bare:
        sell(env, "seller", 45000, 1)
    assert bare.value.status_code == 403 and "demande de prix" in bare.value.detail
    req = ask(env)
    with pytest.raises(HTTPException) as pending:
        sell(env, "seller", 45000, 2, req["id"])
    assert "pas encore validé" in pending.value.detail
    decide(env, req["id"], approve=False)
    with pytest.raises(HTTPException) as rejected:
        sell(env, "seller", 45000, 2, req["id"])
    assert "refusé" in rejected.value.detail


def test_l_accord_est_lie_au_produit_au_prix_a_la_quantite_et_au_vendeur(env):
    req = ask(env, quantity=2)
    decide(env, req["id"])
    for kwargs in (
        dict(who="seller", price=44000, quantity=2),                       # autre prix
        dict(who="seller", price=45000, quantity=3),                       # trop de quantité
        dict(who="seller2", price=45000, quantity=2),                      # autre vendeur
        dict(who="seller", price=900, quantity=2, product=env["other"]),  # autre produit
    ):
        with pytest.raises(HTTPException) as refused:
            sell(env, request_id=req["id"], **kwargs)
        assert refused.value.status_code == 403
    sell(env, "seller", 45000, 1, req["id"])  # quantité moindre : accepté


def test_accord_expire(env):
    req = ask(env)
    decide(env, req["id"])
    row = env["db"].get(PriceRequest, req["id"])
    row.expires_at = now() - timedelta(minutes=1)
    env["db"].commit()
    with pytest.raises(HTTPException) as late:
        sell(env, "seller", 45000, 2, req["id"])
    assert "expiré" in late.value.detail
    assert api.list_requests(db=as_user(env, "seller"), _allowed=None)["items"][0]["status"] == "expired"


def test_seuls_gerant_et_proprietaire_valident_et_le_vendeur_ne_demande_pas_s_il_peut_changer(env):
    req = ask(env)
    assert api.list_requests(db=as_user(env, "manager"), _allowed=None)["pending_count"] == 1
    with pytest.raises(HTTPException) as direct:
        ask(env, who="manager")
    assert direct.value.status_code == 400
    # Le vendeur ne peut pas se valider lui-même : la permission est vérifiée par la route
    from app.rbac import has_permission
    assert not has_permission("SELLER", "sale.price_override")
    assert has_permission("MANAGER", "sale.price_override") and has_permission("OWNER", "sale.price_override")


def test_prix_sous_le_cout_seul_le_proprietaire_valide(env):
    req = ask(env, price=30000)
    listing = api.list_requests(db=as_user(env, "owner"), _allowed=None)
    assert listing["items"][0]["below_cost"] is True
    with pytest.raises(HTTPException) as refused:
        decide(env, req["id"], who="manager")
    assert refused.value.status_code == 403
    assert decide(env, req["id"], who="owner")["status"] == "approved"
    sell(env, "seller", 30000, 2, req["id"])


def test_le_vendeur_ne_voit_que_ses_demandes_et_pas_le_cout(env):
    ask(env, who="seller")
    ask(env, who="seller2", price=44000)
    mine = api.list_requests(db=as_user(env, "seller"), _allowed=None)
    assert mine["can_decide"] is False and len(mine["items"]) == 1
    assert "below_cost" not in mine["items"][0]
    assert len(api.list_requests(db=as_user(env, "owner"), _allowed=None)["items"]) == 2


def test_doublon_et_annulation(env):
    first = ask(env)
    assert ask(env)["id"] == first["id"]
    with pytest.raises(HTTPException) as other:
        api.cancel(first["id"], db=as_user(env, "seller2"), _allowed=None)
    assert other.value.status_code == 403
    assert api.cancel(first["id"], db=as_user(env, "seller"), _allowed=None)["status"] == "cancelled"
    with pytest.raises(HTTPException) as late:
        decide(env, first["id"])
    assert late.value.status_code == 409


def test_prix_identique_au_catalogue_refuse(env):
    with pytest.raises(HTTPException) as same:
        ask(env, price=50000)
    assert same.value.status_code == 400
