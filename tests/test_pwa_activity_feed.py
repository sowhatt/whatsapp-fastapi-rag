"""Journal d'activité : contenu, boutique, droits (vendeur = ses opérations), pagination."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.models.customer import Customer
from app.models.customer_refund import SaleCancellation
from app.models.financial_entry import FinancialEntry
from app.models.inventory_count import InventorySession
from app.models.merchant_user import MerchantUser
from app.models.purchase import Purchase, PurchaseCancellation
from app.models.sale import Sale
from app.models.shop_operation import ShopOperation
from app.models.supplier import Supplier
from app.routers.pwa_activity import router
from tests.test_inventory_count import seed

NOW = datetime(2026, 12, 19, 12, 0, 0)


def make_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def op(db, merchant, shop, user, etype, eid):
    db.add(ShopOperation(merchant_id=merchant.id, shop_id=shop.id, user_id=user.id, entity_type=etype, entity_id=eid))


@pytest.fixture()
def env():
    db = make_db()
    merchant, shop, other_shop, _products = seed(db, stocks=(5,))
    seller = MerchantUser(merchant_id=merchant.id, full_name="Awa Vendeuse", role="SELLER")
    owner = MerchantUser(merchant_id=merchant.id, full_name="Jo Patron", role="OWNER")
    db.add_all([seller, owner])
    db.flush()
    cust = Customer(merchant_id=merchant.id, name="Mme Koffi")
    sup = Supplier(merchant_id=merchant.id, name="Grossiste Cotonou")
    db.add_all([cust, sup])
    db.flush()

    # ventes : 1 du vendeur (client), 1 du patron, 1 d'une autre boutique
    s1 = Sale(merchant_id=merchant.id, sale_number=1, customer_id=cust.id, total_amount=1500, created_at=NOW - timedelta(hours=3))
    s2 = Sale(merchant_id=merchant.id, sale_number=2, total_amount=700, created_at=NOW - timedelta(hours=2))
    s3 = Sale(merchant_id=merchant.id, sale_number=3, total_amount=999, created_at=NOW - timedelta(hours=1))
    db.add_all([s1, s2, s3]); db.flush()
    op(db, merchant, shop, seller, "sale", s1.id)
    op(db, merchant, shop, owner, "sale", s2.id)
    op(db, merchant, other_shop, owner, "sale", s3.id)

    p1 = Purchase(merchant_id=merchant.id, supplier_id=sup.id, total_amount=8000, created_at=NOW - timedelta(hours=5))
    db.add(p1); db.flush()
    op(db, merchant, shop, owner, "purchase", p1.id)

    e1 = FinancialEntry(merchant_id=merchant.id, entry_type="expense", amount=2500, label="Transport", origin_kind="manual", created_at=NOW - timedelta(hours=4))
    e2 = FinancialEntry(merchant_id=merchant.id, entry_type="expense", amount=300, label="Auto-lié", origin_kind="linked", created_at=NOW - timedelta(hours=4))
    e3 = FinancialEntry(merchant_id=merchant.id, entry_type="income", amount=100, label="Entrée", origin_kind="manual", created_at=NOW - timedelta(hours=4))
    db.add_all([e1, e2, e3]); db.flush()
    for e in (e1, e2, e3):
        op(db, merchant, shop, owner, "financial_entry", e.id)

    db.add(SaleCancellation(sale_id=s2.id, merchant_id=merchant.id, shop_id=shop.id, actor_user_id=owner.id,
                            receivable_waived=0, refundable_amount=0, reason="Erreur de saisie",
                            cancelled_at=(NOW - timedelta(minutes=30)).replace(tzinfo=timezone.utc)))
    db.add(PurchaseCancellation(purchase_id=p1.id, merchant_id=merchant.id, shop_id=shop.id, actor_user_id=owner.id,
                                payable_waived=0, refundable_amount=0, reason="Doublon",
                                cancelled_at=(NOW - timedelta(minutes=20)).replace(tzinfo=timezone.utc)))
    db.add(InventorySession(merchant_id=merchant.id, shop_id=shop.id, kind="daily", status="CLOSED",
                            created_by_user_id=seller.id, created_at=NOW - timedelta(minutes=10)))
    db.commit()

    app = FastAPI()
    app.include_router(router, prefix="/pwa")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    def as_role(role, user_id):
        db.info["pwa_user_id"] = user_id
        db.info["pwa_role"] = role

    return client, db, seller, owner, as_role


def feed(client, **params):
    r = client.get("/pwa/activity/feed", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_owner_sees_everything_of_current_shop_newest_first(env):
    client, db, seller, owner, as_role = env
    as_role("OWNER", owner.id)
    body = feed(client)
    assert body["scope"] == "all"
    kinds = [i["kind"] for i in body["items"]]
    assert sorted(kinds) == sorted(["inventory", "cancellation", "cancellation", "sale", "sale", "expense", "purchase"])
    ats = [i["at"] for i in body["items"]]
    assert ats == sorted(ats, reverse=True)
    titles = " | ".join(i["title"] for i in body["items"])
    assert "n° 3" not in titles  # autre boutique
    assert "Auto-lié" not in " ".join(i["detail"] for i in body["items"])  # dépense liée ignorée
    assert "Entrée" not in " ".join(i["detail"] for i in body["items"])  # revenu ignoré


def test_seller_sees_only_own_operations(env):
    client, db, seller, owner, as_role = env
    as_role("SELLER", seller.id)
    body = feed(client)
    assert body["scope"] == "own"
    got = {(i["kind"], i["title"]) for i in body["items"]}
    assert got == {("sale", "Vente n° 1"), ("inventory", "Comptage du jour")}
    assert all(i["user_name"] == "Awa Vendeuse" for i in body["items"])


def test_filter_by_kind_and_content(env):
    client, db, seller, owner, as_role = env
    as_role("MANAGER", owner.id)
    sales = feed(client, kind="sale")["items"]
    assert [i["amount"] for i in sales] == [700, 1500]
    assert sales[1]["detail"] == "Mme Koffi" and sales[0]["detail"] == "Client de passage"
    purchase = feed(client, kind="purchase")["items"][0]
    assert purchase["detail"] == "Grossiste Cotonou" and purchase["amount"] == 8000 and purchase["sign"] == -1
    cancels = feed(client, kind="cancellation")["items"]
    assert {c["detail"] for c in cancels} == {"Erreur de saisie", "Doublon"}
    assert feed(client, kind="expense")["items"][0]["detail"] == "Transport"


def test_pagination_with_before(env):
    client, db, seller, owner, as_role = env
    as_role("OWNER", owner.id)
    page1 = feed(client, limit=3)
    assert len(page1["items"]) == 3 and page1["has_more"] is True
    page2 = feed(client, limit=3, before=page1["items"][-1]["at"])
    ids1 = {(i["kind"], i["id"]) for i in page1["items"]}
    assert not ids1 & {(i["kind"], i["id"]) for i in page2["items"]}
    assert page2["items"] and page2["items"][0]["at"] < page1["items"][-1]["at"]


def test_requires_a_shop(env):
    client, db, seller, owner, as_role = env
    as_role("OWNER", owner.id)
    db.info.pop("pwa_shop_id", None)
    assert client.get("/pwa/activity/feed").status_code == 409


def test_feed_is_read_only(env):
    client, db, seller, owner, as_role = env
    as_role("OWNER", owner.id)
    before = (db.query(Sale).count(), db.query(ShopOperation).count(), db.query(FinancialEntry).count())
    feed(client); feed(client, kind="sale")
    assert before == (db.query(Sale).count(), db.query(ShopOperation).count(), db.query(FinancialEntry).count())
