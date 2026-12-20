"""Réception séparée : 100 packs d'eau achetés, 50 approvisionnés d'abord (PostgreSQL)."""
import os
import random
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.purchase_item import PurchaseItem
from app.models.shop import Shop
from app.routers.purchases import _cancel_purchase, _create_purchase
from app.schemas.purchase import (
    CancelPurchasePayload, PurchaseCreate, PurchaseItemCreate, ReceiveLine, ReceivePayload, UndeliveredPayload,
)
from app.services import purchase_reception
from app.services.shop_context_service import get_effective_stock, set_initial_shop_stock

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DATABASE_URL.startswith("postgresql"), reason="PostgreSQL requis")


@pytest.fixture()
def env():
    engine = create_engine(DATABASE_URL)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number=f"2299{random.randint(1000000, 9999999)}", subscription_status="pilot")
    db.add(merchant)
    db.flush()
    shop = Shop(merchant_id=merchant.id, name="A", code=f"a{merchant.id}")
    db.add(shop)
    db.flush()
    set_current_merchant(db, merchant.id)
    db.info["pwa_shop_id"] = shop.id
    water = Product(merchant_id=merchant.id, name="Pack eau", unit="pack", stock=0, threshold=0,
                    price=0, purchase_price=0, created_at=datetime.utcnow())
    db.add(water)
    db.flush()
    set_initial_shop_stock(water, 0, db)

    def buy(quantity, unit_cost, mode="separate"):
        payload = PurchaseCreate(
            items=[PurchaseItemCreate(product_id=water.id, quantity=quantity, unit_cost=unit_cost)],
            paid_amount=quantity * unit_cost, payment_channel="cash", reception=mode,
        )
        purchase = _create_purchase(payload, db)
        db.flush()
        item = db.query(PurchaseItem).filter_by(purchase_id=purchase.id).one()
        return purchase, item

    yield {"db": db, "water": water, "buy": buy}
    db.rollback()
    db.close()
    engine.dispose()


def stock(env):
    env["db"].flush()
    return get_effective_stock(env["water"], env["db"])


def test_achat_separe_n_entre_pas_en_stock_puis_reception_partielle_50_sur_100(env):
    purchase, item = env["buy"](100, 1000)
    assert stock(env) == 0 and purchase.reception_mode == "separate"
    assert purchase_reception.pending_by_purchase(env["db"], [purchase.id]) == {purchase.id: 100}

    out = purchase_reception.receive_lines(
        env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=50, sale_price=1400)], can_set_price=True)
    assert out[0]["remaining"] == 50
    assert stock(env) == 50
    assert env["water"].price == 1400
    assert env["water"].purchase_price == 1000

    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=50)], can_set_price=True)
    assert stock(env) == 100
    assert purchase_reception.pending_by_purchase(env["db"], [purchase.id]) == {purchase.id: 0}


def test_on_ne_peut_pas_recevoir_plus_que_le_reste(env):
    _, item = env["buy"](100, 1000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=50)], can_set_price=True)
    with pytest.raises(HTTPException) as exc:
        purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=51)], can_set_price=True)
    assert "il reste 50" in exc.value.detail
    assert stock(env) == 50


def test_deux_achats_30_apres_50_restants_sont_listes_par_produit_le_plus_ancien_d_abord(env):
    p1, i1 = env["buy"](100, 1000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=i1.id, quantity=50)], can_set_price=True)
    p2, i2 = env["buy"](30, 1200)
    listing = purchase_reception.to_receive(env["db"])
    assert len(listing) == 1 and listing[0]["total"] == 80
    assert [line["pending"] for line in listing[0]["lines"]] == [50, 30]
    assert [line["purchase_id"] for line in listing[0]["lines"]] == [p1.id, p2.id]


def test_cout_moyen_pondere_a_chaque_reception(env):
    _, i1 = env["buy"](10, 1000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=i1.id, quantity=10)], can_set_price=True)
    _, i2 = env["buy"](10, 2000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=i2.id, quantity=10)], can_set_price=True)
    assert env["water"].purchase_price == 1500


def test_non_livre_solde_le_reste_sans_stock(env):
    purchase, item = env["buy"](100, 1000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=60)], can_set_price=True)
    out = purchase_reception.mark_undelivered(env["db"], UndeliveredPayload(purchase_item_id=item.id, quantity=40))
    assert out["remaining"] == 0 and out["to_recover_amount"] == 40000
    assert stock(env) == 60
    assert purchase_reception.to_receive(env["db"]) == []


def test_achat_immediat_inchange_et_non_receptionnable(env):
    purchase, item = env["buy"](20, 1000, mode="immediate")
    assert stock(env) == 20 and item.received_quantity == 20
    with pytest.raises(HTTPException):
        purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=1)], can_set_price=True)


def test_annulation_d_un_achat_partiellement_recu_retire_seulement_le_recu(env):
    purchase, item = env["buy"](100, 1000)
    purchase_reception.receive_lines(env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=50)], can_set_price=True)
    _cancel_purchase(purchase.id, CancelPurchasePayload(reason="erreur"), env["db"])
    env["db"].flush()
    assert stock(env) == 0
    assert purchase.status == "cancelled"
    assert purchase_reception.to_receive(env["db"]) == []


def test_prix_de_vente_ignore_sans_droit_de_modifier_le_catalogue(env):
    _, item = env["buy"](10, 1000)
    purchase_reception.receive_lines(
        env["db"], [ReceiveLine(purchase_item_id=item.id, quantity=10, sale_price=1500)], can_set_price=False)
    assert env["water"].price == 0 and stock(env) == 10


def test_non_livre_previent_le_patron_sans_bloquer(env, monkeypatch):
    from app.routers import purchases as purchases_router
    from app.services import push as push_service

    _purchase, item = env["buy"](10, 500)
    sent = []
    monkeypatch.setattr(push_service, "notify_background", lambda merchant_id, payload, exclude_user_id=None: sent.append(payload))
    monkeypatch.setattr(env["db"], "commit", env["db"].flush)
    out = purchases_router.mark_purchase_undelivered(
        UndeliveredPayload(purchase_item_id=item.id, quantity=4), db=env["db"], _allowed=None)
    assert out["undelivered"] == 4
    assert sent and sent[0]["title"] == "Marchandise non livrée" and "4 × Pack eau" in sent[0]["body"]
