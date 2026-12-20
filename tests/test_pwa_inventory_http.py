"""T3 — Routes de comptage : droits, comptage à l'aveugle, liste du jour, cycle complet."""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.models.merchant_user import MerchantUser
from app.models.product_barcode import ProductBarcode
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.routers.pwa_inventory import router
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from tests.test_inventory_count import seed


def make_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


@pytest.fixture()
def env():
    db = make_db()
    merchant, shop, _other, products = seed(db, stocks=(50, 20, 10))
    app = FastAPI()
    app.include_router(router, prefix="/pwa")

    def get_test_db():
        return db

    app.dependency_overrides[get_db] = get_test_db
    client = TestClient(app)

    def as_role(role, user_id=None):
        db.info["pwa_user_id"] = user_id
        db.info["pwa_role"] = role

    return client, db, shop, products, as_role


def _stock(db, shop, product):
    return db.query(ShopInventory.stock).filter_by(shop_id=shop.id, product_id=product.id).scalar()


def test_accountant_cannot_count(env):
    client, db, shop, products, as_role = env
    as_role("ACCOUNTANT", 5)
    assert client.post("/pwa/inventory/daily").status_code == 403


def test_seller_counts_blind_and_never_sees_stock_or_variance(env):
    client, db, shop, products, as_role = env
    as_role("SELLER", 1)
    body = client.post("/pwa/inventory/daily").json()
    assert body["blind"] is True and body["can_see_numbers"] is False
    sid, line = body["id"], body["lines"][0]
    assert "expected_qty" not in line and "variance" not in line
    out = client.post(f"/pwa/inventory/sessions/{sid}/count", json={"product_id": line["product_id"], "counted_qty": 7}).json()
    assert all("expected_qty" not in l and "variance" not in l for l in out["lines"])
    done = client.post(f"/pwa/inventory/sessions/{sid}/reconcile").json()
    assert all("expected_qty" not in l and "variance" not in l for l in done["lines"])


def test_seller_cannot_approve_or_apply_or_open_a_full_count(env):
    client, db, shop, products, as_role = env
    as_role("SELLER", 1)
    sid = client.post("/pwa/inventory/daily").json()["id"]
    assert client.post(f"/pwa/inventory/sessions/{sid}/apply").status_code == 403
    assert client.post("/pwa/inventory/lines/1/review", json={"approve": True, "reason": "x"}).status_code == 403
    assert client.post("/pwa/inventory/sessions", json={"kind": "full"}).status_code == 403


def test_daily_list_is_the_same_all_day_and_never_moves_stock(env):
    client, db, shop, products, as_role = env
    as_role("MANAGER", 2)
    first = client.post("/pwa/inventory/daily").json()
    second = client.post("/pwa/inventory/daily").json()
    assert first["id"] == second["id"]
    assert [l["product_id"] for l in first["lines"]] == [l["product_id"] for l in second["lines"]]
    assert [_stock(db, shop, p) for p in products] == [50, 20, 10]


def test_full_cycle_manager_counts_approves_applies(env):
    client, db, shop, products, as_role = env
    as_role("MANAGER", 2)
    sid = client.post("/pwa/inventory/sessions", json={"kind": "partial", "product_ids": [products[0].id]}).json()["id"]
    client.post(f"/pwa/inventory/sessions/{sid}/count", json={"product_id": products[0].id, "counted_qty": 45})
    rec = client.post(f"/pwa/inventory/sessions/{sid}/reconcile").json()
    line = rec["lines"][0]
    assert line["variance"] == -5 and line["status"] == "review"
    assert _stock(db, shop, products[0]) == 50                       # compter ne change rien
    no_reason = client.post(f"/pwa/inventory/lines/{line['id']}/review", json={"approve": True})
    assert no_reason.status_code == 409                             # motif obligatoire
    client.post(f"/pwa/inventory/lines/{line['id']}/review", json={"approve": True, "reason": "casse"})
    applied = client.post(f"/pwa/inventory/sessions/{sid}/apply").json()
    assert applied["status"] == "APPLIED" and applied["adjustments_applied"] == 1
    assert _stock(db, shop, products[0]) == 45
    again = client.post(f"/pwa/inventory/sessions/{sid}/apply").json()
    assert again["adjustments_applied"] == 0 and _stock(db, shop, products[0]) == 45


def test_non_blind_session_shows_numbers_to_a_counter(env):
    client, db, shop, products, as_role = env
    as_role("MANAGER", 2)
    sid = client.post("/pwa/inventory/sessions", json={"kind": "partial", "blind": False, "product_ids": [products[1].id]}).json()["id"]
    as_role("SELLER", 1)
    client.post(f"/pwa/inventory/sessions/{sid}/count", json={"product_id": products[1].id, "counted_qty": 20})
    body = client.post(f"/pwa/inventory/sessions/{sid}/reconcile").json()
    assert body["can_see_numbers"] is True and body["lines"][0]["variance"] == 0


def test_invalid_input_is_rejected(env):
    client, db, shop, products, as_role = env
    as_role("MANAGER", 2)
    sid = client.post("/pwa/inventory/sessions", json={"kind": "partial", "product_ids": [products[0].id]}).json()["id"]
    assert client.post(f"/pwa/inventory/sessions/{sid}/count", json={"product_id": products[0].id, "counted_qty": -3}).status_code == 422
    assert client.post(f"/pwa/inventory/sessions/{sid}/count", json={"product_id": 99999, "counted_qty": 3}).status_code == 409
    assert client.get("/pwa/inventory/sessions/99999").status_code == 404


def test_barcode_lookup_finds_product_without_leaking_stock_or_price(env):
    client, db, shop, products, as_role = env
    db.add(ProductBarcode(merchant_id=products[0].merchant_id, product_id=products[0].id, barcode="3017620422003"))
    db.commit()
    as_role("SELLER", 1)
    r = client.get("/pwa/inventory/barcode/3017620422003")
    assert r.status_code == 200
    body = r.json()
    assert body == {"product_id": products[0].id, "name": products[0].name, "barcode": "3017620422003"}
    assert not {"stock", "price", "purchase_price"} & set(body)


def test_barcode_lookup_unknown_invalid_and_forbidden(env):
    client, db, shop, products, as_role = env
    as_role("SELLER", 1)
    assert client.get("/pwa/inventory/barcode/3017620422003").status_code == 404
    assert client.get("/pwa/inventory/barcode/12").status_code == 422
    as_role("ACCOUNTANT", 5)
    assert client.get("/pwa/inventory/barcode/3017620422003").status_code == 403


def test_barcode_lookup_does_not_cross_merchants(env):
    client, db, shop, products, as_role = env
    db.add(ProductBarcode(merchant_id=products[0].merchant_id + 99, product_id=products[0].id, barcode="3017620422003"))
    db.commit()
    as_role("SELLER", 1)
    assert client.get("/pwa/inventory/barcode/3017620422003").status_code == 404
