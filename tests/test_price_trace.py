"""Trace des prix modifiés à la vente et écran « Prix modifiés »."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.routers.pwa_price_changes import list_price_changes
from app.routers.sales import create_sale
from app.schemas.sale import SaleCreate, SaleItemCreate


@pytest.fixture()
def env():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number="22997007001", subscription_status="pilot")
    db.add(merchant)
    db.commit()
    set_current_merchant(db, merchant.id)
    owner = MerchantUser(merchant_id=merchant.id, full_name="Patron", role="OWNER", is_active=True)
    manager = MerchantUser(merchant_id=merchant.id, full_name="Koffi", role="MANAGER", is_active=True)
    product = Product(name="Riz", unit="Sac", price=50000, purchase_price=40000, stock=100, initial_stock=100)
    db.add_all([owner, manager, product])
    db.commit()
    yield {"db": db, "owner": owner, "manager": manager, "product": product}
    db.close()
    engine.dispose()


def sell(env, user, role, price=None, reason=None, quantity=1):
    db = env["db"]
    db.info["pwa_user_id"] = user.id
    db.info["pwa_role"] = role
    item = SaleItemCreate(product_id=env["product"].id, quantity=quantity,
                          unit_price=price, price_reason=reason)
    paid = (price if price is not None else env["product"].price) * quantity
    return create_sale(SaleCreate(items=[item], paid_amount=paid), db=db, _allowed=None)


def last_item(env):
    return env["db"].query(SaleItem).order_by(SaleItem.id.desc()).first()


def test_prix_catalogue_garde_le_prix_de_reference_sans_auteur(env):
    sell(env, env["manager"], "MANAGER")
    item = last_item(env)
    assert item.catalog_price_snapshot == 50000
    assert item.price_changed_by_user_id is None and item.price_change_reason is None


def test_changement_de_prix_enregistre_auteur_et_motif(env):
    sell(env, env["manager"], "MANAGER", price=45000, reason="  Client fidèle  ", quantity=2)
    item = last_item(env)
    assert (item.catalog_price_snapshot, item.unit_price) == (50000, 45000)
    assert item.price_changed_by_user_id == env["manager"].id
    assert item.price_change_reason == "Client fidèle"


def test_le_motif_est_ignore_si_le_prix_est_celui_du_catalogue(env):
    sell(env, env["manager"], "MANAGER", price=50000, reason="inutile")
    assert last_item(env).price_change_reason is None


def test_le_vendeur_reste_bloque_sur_le_prix(env):
    with pytest.raises(HTTPException) as refused:
        sell(env, env["manager"], "SELLER", price=45000, reason="essai")
    assert refused.value.status_code == 403


def test_ecran_prix_modifies_totaux_auteurs_et_vente_a_perte(env):
    sell(env, env["manager"], "MANAGER", price=45000, reason="Fidèle", quantity=2)  # rabais 10 000
    sell(env, env["owner"], "OWNER", price=38000, reason="Solde")                    # rabais 12 000, sous coût
    sell(env, env["manager"], "MANAGER", price=55000)                                # majoration 5 000
    sell(env, env["manager"], "MANAGER")                                             # prix catalogue : absent
    report = list_price_changes(days=30, db=env["db"], _allowed=None)
    assert report["count"] == 3
    assert report["total_discount"] == 22000 and report["total_increase"] == 5000
    assert report["below_cost_count"] == 1
    authors = {row["author"]: row for row in report["by_user"]}
    assert authors["Koffi"]["count"] == 2 and authors["Koffi"]["discount"] == 10000
    assert authors["Patron"]["discount"] == 12000
    solde = next(i for i in report["items"] if i["reason"] == "Solde")
    assert solde["below_cost"] is True and solde["gap"] == -12000
    sans_motif = next(i for i in report["items"] if i["applied_price"] == 55000)
    assert sans_motif["reason"] is None


def test_ventes_annulees_et_anciennes_lignes_sont_exclues(env):
    sell(env, env["manager"], "MANAGER", price=45000, reason="A")
    sell(env, env["manager"], "MANAGER", price=44000, reason="B")
    cancelled = env["db"].query(Sale).order_by(Sale.id).first()
    cancelled.status = "cancelled"
    old = last_item(env)
    old.catalog_price_snapshot = None  # ligne d'avant la trace
    env["db"].commit()
    assert list_price_changes(days=30, db=env["db"], _allowed=None)["count"] == 0
