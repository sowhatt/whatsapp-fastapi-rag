"""Stock 360 : fiabilité des feux, des écarts et de la confidentialité des coûts.

Utilise PostgreSQL (le calcul des mouvements emploie GREATEST/LEAST).
"""
import os
import random
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.shop import Shop
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from app.routers.products import update_product
from app.routers.pwa_stock_intelligence import stock_360, stock_intelligence
from app.schemas.product import ProductUpdate
from app.services.shop_context_service import set_initial_shop_stock
from app.services.stock_360_service import get_stock_360

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"), reason="PostgreSQL requis"
)


@pytest.fixture()
def env():
    engine = create_engine(DATABASE_URL)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(
        whatsapp_number=f"2299{random.randint(1000000, 9999999)}", subscription_status="pilot"
    )
    db.add(merchant)
    db.flush()
    shop_a = Shop(merchant_id=merchant.id, name="A", code=f"a{merchant.id}")
    shop_b = Shop(merchant_id=merchant.id, name="B", code=f"b{merchant.id}")
    db.add_all([shop_a, shop_b])
    db.flush()
    set_current_merchant(db, merchant.id)
    db.info["pwa_shop_id"] = shop_a.id
    created = datetime.utcnow() - timedelta(days=60)

    def product(name, stock, price=1000, cost=700, in_shop=True):
        item = Product(
            merchant_id=merchant.id, name=name, unit="u", stock=0, threshold=0,
            price=price, purchase_price=cost, created_at=created,
        )
        db.add(item)
        db.flush()
        if in_shop:
            set_initial_shop_stock(item, stock, db)
        return item

    yield {"db": db, "merchant": merchant, "shop": shop_a, "product": product}
    db.rollback()
    db.close()
    engine.dispose()


def rows(env):
    items = get_stock_360(merchant_id=env["merchant"].id, shop_id=env["shop"].id, db=env["db"])
    return {item.product_name: item for item in items}


def test_un_produit_d_une_autre_boutique_n_est_pas_liste_en_rupture(env):
    env["product"]("Ici", 10)
    env["product"]("Autre boutique", 0, in_shop=False)
    assert set(rows(env)) == {"Ici"}


def test_un_stock_dormant_est_signale_surstock_et_pas_sain(env):
    env["product"]("Dormant", 50)
    item = rows(env)["Dormant"]
    assert item.status == "dormant" and item.traffic_light == "purple"


def test_une_correction_depuis_la_fiche_produit_est_tracee(env):
    db = env["db"]
    item = env["product"]("Riz", 20)
    update_product(item.id, ProductUpdate(stock=5), db=db, _allowed=None)
    line = rows(env)["Riz"]
    assert line.current_stock == 5
    assert line.adjustments == -15
    assert line.unexplained_gap == 0
    movement = db.query(StockMovement).filter_by(product_id=item.id).one()
    assert movement.movement_type == "inventory_adjustment" and movement.quantity == -15


def test_un_changement_sans_mouvement_ressort_comme_ecart(env):
    from app.models.shop_inventory import ShopInventory

    db = env["db"]
    item = env["product"]("Ecart", 20)
    inventory = db.query(ShopInventory).filter_by(product_id=item.id).one()
    inventory.stock = 5  # ancienne correction, jamais tracée
    db.flush()
    assert rows(env)["Ecart"].unexplained_gap == -15


def test_un_stock_inchange_ne_cree_pas_de_mouvement(env):
    db = env["db"]
    item = env["product"]("Stable", 12)
    update_product(item.id, ProductUpdate(stock=12), db=db, _allowed=None)
    assert db.query(StockMovement).filter_by(product_id=item.id).count() == 0


def test_les_couts_et_marges_sont_masques_sans_droit_bilan(env):
    db = env["db"]
    env["product"]("Coût", 10)
    owner = stock_360(target_cover_days=30, safety_days=7, db=db, _allowed=None)
    assert owner.costs_visible and owner.summary.cost_value == 7000
    db.info["pwa_user_id"] = 99
    db.info["pwa_role"] = "SELLER"
    seller = stock_360(target_cover_days=30, safety_days=7, db=db, _allowed=None)
    assert seller.costs_visible is False
    assert seller.summary.cost_value is None and seller.summary.potential_margin is None
    assert seller.items[0].purchase_price is None and seller.items[0].cost_value is None
    assert seller.summary.retail_value == 10000  # le prix de vente reste visible
    intelligence = stock_intelligence(target_cover_days=30, safety_days=7, db=db, _allowed=None)
    assert intelligence.summary.stock_value is None
    assert intelligence.items[0].purchase_price is None and intelligence.items[0].gross_margin_30d is None


def test_les_produits_sans_prix_d_achat_sont_comptes(env):
    env["product"]("Sans coût", 10, cost=0)
    env["product"]("Avec coût", 10, cost=700)
    assert stock_360(target_cover_days=30, safety_days=7, db=env["db"], _allowed=None).summary.missing_cost_count == 1


def test_liste_produits_marque_les_produits_hors_boutique(env):
    from app.routers.products import list_products

    env["product"]("Ici", 10)
    env["product"]("Autre boutique", 0, in_shop=False)
    env["db"].flush()
    out = {p.name: p.in_shop for p in list_products(category_id=None, db=env["db"])}
    assert out == {"Ici": True, "Autre boutique": False}
