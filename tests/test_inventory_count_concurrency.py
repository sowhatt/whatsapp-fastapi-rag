"""T2 — Application d'un comptage : deux requêtes simultanées ne créent qu'un ajustement.

Exige PostgreSQL (SQLite ignore les verrous de ligne).
"""
import os
import threading
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.db.tenant import set_current_merchant
from app.models.inventory_count import InventoryLine
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.services import inventory_count as ic
from app.services.shop_context_service import set_initial_shop_stock

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DATABASE_URL.startswith("postgresql"), reason="PostgreSQL requis")

T0 = datetime(2026, 12, 17, 9, 0, 0)


def test_double_apply_in_parallel_creates_one_adjustment():
    engine = create_engine(DATABASE_URL)
    Session = sessionmaker(bind=engine)

    setup = Session()
    merchant = Merchant(whatsapp_number="22900000555", subscription_status="pilot")
    setup.add(merchant)
    setup.flush()
    shop = Shop(merchant_id=merchant.id, name="Centre", code="c-inv")
    setup.add(shop)
    setup.flush()
    set_current_merchant(setup, merchant.id)
    setup.info["pwa_shop_id"] = shop.id
    product = Product(merchant_id=merchant.id, name="Cola", unit="u", stock=0, threshold=0, price=500, purchase_price=300)
    setup.add(product)
    setup.flush()
    set_initial_shop_stock(product, 50, setup)
    session = ic.create_session(setup, kind="daily", product_ids=[product.id], created_by=None, now=T0)
    ic.record_count(setup, session.id, product.id, 45, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(setup, session.id)
    line = setup.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(setup, line.id, approve=True, reviewer_id=None, reason="casse")
    setup.commit()
    ids = dict(merchant=merchant.id, shop=shop.id, product=product.id, session=session.id)
    setup.close()

    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker():
        db = Session()
        try:
            set_current_merchant(db, ids["merchant"])
            db.info["pwa_shop_id"] = ids["shop"]
            barrier.wait(timeout=10)
            ic.apply_session(db, ids["session"], applied_by=None)
            db.commit()
        except BaseException as exc:  # noqa: BLE001
            db.rollback()
            errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    check = Session()
    set_current_merchant(check, ids["merchant"])
    stock = check.query(ShopInventory.stock).filter_by(shop_id=ids["shop"], product_id=ids["product"]).scalar()
    adjustments = (
        check.query(func.count(StockMovement.id))
        .filter(StockMovement.product_id == ids["product"], StockMovement.movement_type == ic.ADJUSTMENT_TYPE)
        .scalar()
    )
    check.close()
    assert errors == []
    assert adjustments == 1
    assert stock == 45
