"""Lot G : le moteur de stock du bot WhatsApp lit les données réelles.

Créer un produit, vendre, interroger le moteur du bot : les chiffres sont
à jour sans rafraîchir mv_stock_analytics (vue matérialisée périmée).
Nécessite PostgreSQL (DATABASE_URL) ; tout est annulé en fin de test.
"""
import os
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import schema as _schema  # noqa: F401 - enregistre les modèles
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.services.inventory_intelligence_service import (
    get_inventory_intelligence,
)
from app.services.inventory_queries_service import handle_inventory_query

URL = os.environ.get("DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not URL.startswith("postgresql"),
    reason="PostgreSQL requis",
)


@pytest.fixture()
def db():
    engine = create_engine(URL)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def seed(db, *, created_days_ago=0):
    merchant = Merchant(
        whatsapp_number=f"2299{datetime.utcnow():%H%M%S%f}"[:15],
        subscription_status="pilot",
    )
    db.add(merchant)
    db.flush()
    shop = Shop(merchant_id=merchant.id, name="Centre", code="centre")
    db.add(shop)
    db.flush()
    product = Product(
        merchant_id=merchant.id,
        name="Riz lot G",
        unit="sac",
        stock=999,  # stock historique : ignoré quand la boutique a un stock
        threshold=2,
        price=10000,
        purchase_price=8000,
        created_at=datetime.utcnow() - timedelta(days=created_days_ago, hours=-1),
    )
    db.add(product)
    db.flush()
    inventory = ShopInventory(
        merchant_id=merchant.id,
        shop_id=shop.id,
        product_id=product.id,
        stock=10,
        threshold=2,
    )
    db.add(inventory)
    db.flush()
    return merchant, shop, product, inventory


def sell(db, merchant, shop, product, inventory, quantity):
    sale = Sale(
        merchant_id=merchant.id,
        total_amount=quantity * product.price,
        paid_amount=quantity * product.price,
        status="paid",
    )
    db.add(sale)
    db.flush()
    db.add(SaleItem(
        sale_id=sale.id,
        product_id=product.id,
        quantity=quantity,
        unit_price=product.price,
        unit_cost_snapshot=product.purchase_price,
        line_total=quantity * product.price,
        status="paid",
    ))
    db.add(ShopOperation(
        merchant_id=merchant.id,
        shop_id=shop.id,
        entity_type="sale",
        entity_id=sale.id,
    ))
    inventory.stock -= quantity
    db.flush()


def only(metrics, product):
    return next(m for m in metrics if m.product_id == product.id)


def test_bot_engine_reads_live_data_without_refreshing_view(db):
    merchant, shop, product, inventory = seed(db, created_days_ago=3)

    # Produit tout juste créé, jamais vendu : visible et « nouveau ».
    metric = only(get_inventory_intelligence(merchant_id=merchant.id, db=db), product)
    assert metric.stock == 10
    assert metric.status == "new"
    assert metric.created_at is not None

    sell(db, merchant, shop, product, inventory, 8)

    # Bot sans boutique liée (agrégé toutes boutiques).
    metric = only(get_inventory_intelligence(merchant_id=merchant.id, db=db), product)
    assert metric.stock == 2
    assert metric.sold_30d == 8
    # 8 ventes en 3 jours mais plancher de 7 jours : ~1,14/jour.
    assert metric.velocity_30d == pytest.approx(8 / 7, abs=0.01)
    assert metric.status == "replenish"
    assert metric.traffic_light == "red"  # couverture < 2 jours

    text = handle_inventory_query(
        query_type="stockout_risk", merchant_id=merchant.id, db=db,
    )
    assert "Riz lot G" in text and "2 sac" in text

    overview = handle_inventory_query(
        query_type="inventory_overview", merchant_id=merchant.id, db=db,
    )
    assert "À commander : 1 produit(s)" in overview

    # Bot lié à une boutique : mêmes chiffres.
    db.info["resolved_shop_id"] = shop.id
    metric = only(get_inventory_intelligence(merchant_id=merchant.id, db=db), product)
    assert (metric.stock, metric.sold_30d) == (2, 8)


def test_other_shop_sales_are_not_counted_in_shop_mode(db):
    merchant, shop, product, inventory = seed(db, created_days_ago=40)
    other = Shop(merchant_id=merchant.id, name="Nord", code="nord")
    db.add(other)
    db.flush()
    other_inv = ShopInventory(
        merchant_id=merchant.id, shop_id=other.id,
        product_id=product.id, stock=5, threshold=1,
    )
    db.add(other_inv)
    db.flush()
    sell(db, merchant, other, product, other_inv, 4)

    shop_metric = only(
        get_inventory_intelligence(merchant_id=merchant.id, db=db, shop_id=shop.id),
        product,
    )
    assert (shop_metric.stock, shop_metric.sold_30d) == (10, 0)

    all_metric = only(get_inventory_intelligence(merchant_id=merchant.id, db=db), product)
    assert (all_metric.stock, all_metric.sold_30d) == (11, 4)
    assert all_metric.threshold == 3
