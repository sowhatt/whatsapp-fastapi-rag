"""Une commande Online remise au client devient une vraie vente du Shop."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.catalog_service import publish_product
from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.internal.order_service import update_order_status
from app.domains.online.internal.payment_service import update_payment_status
from app.domains.online.internal.shop_sale_bridge import sale_key
from app.domains.online.internal.store_service import get_or_create_store
from app.domains.online.public.cart import create_cart, set_cart_item
from app.domains.online.public.checkout import checkout_cart
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser  # noqa: F401  (FK de ShopOperation.user_id)
from app.models.payment import Payment
from app.models.payment_allocation import PaymentAllocation
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from app.services.live_finance_service import live_financial_metrics
from scripts.check_online_sales import unattached_sales


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    yield session
    session.close()


def _setup(db, number, *, qty=2):
    merchant = Merchant(whatsapp_number=number, shop_name=f"Boutique {number}")
    db.add(merchant); db.commit(); db.refresh(merchant)
    product = Product(merchant_id=merchant.id, name="Huile", unit="Bidon", price=5000,
                      purchase_price=4000, stock=0, initial_stock=10, threshold=0)
    db.add(product); db.commit(); db.refresh(product)
    shop = Shop(merchant_id=merchant.id, name="Principale", code="A")
    db.add(shop); db.commit(); db.refresh(shop)
    db.add(ShopInventory(merchant_id=merchant.id, shop_id=shop.id, product_id=product.id, stock=10))
    db.commit()
    store = get_or_create_store(merchant_id=merchant.id, db=db)
    publish_product(merchant_id=merchant.id, product_id=product.id, db=db)
    cart = create_cart(slug=store.slug, db=db)
    set_cart_item(slug=store.slug, token=cart["token"], product_id=product.id, quantity=qty, db=db)
    result = checkout_cart(slug=store.slug, token=cart["token"], customer_name="Client",
                           customer_phone="+2290002", delivery_mode="pickup",
                           delivery_address=None, notes=None, db=db)
    order = db.query(OnlineOrder).filter(OnlineOrder.id == result["id"]).one()
    return merchant, shop, product, order


def _advance(db, merchant, order, upto="completed"):
    for status in ["confirmed", "preparing", "ready", "completed"]:
        update_order_status(merchant_id=merchant.id, order_id=order.id, status=status, db=db)
        if status == upto:
            return


def _pay(db, merchant, order):
    update_payment_status(merchant_id=merchant.id, order_id=order.id, status="paid", db=db)


def test_commande_remise_non_payee_cree_une_creance(db):
    merchant, shop, product, order = _setup(db, "bridge-credit", qty=2)
    _advance(db, merchant, order)

    sale = db.query(Sale).filter_by(merchant_id=merchant.id).one()
    assert sale.offline_sale_id == sale_key(order.id)
    assert (sale.total_amount, sale.paid_amount, sale.remaining_amount, sale.status) == (
        10000, 0, 10000, "credit")
    assert sale.sale_number == 1
    item = db.query(SaleItem).filter_by(sale_id=sale.id).one()
    assert (item.product_id, item.quantity, item.unit_price, item.unit_cost_snapshot,
            item.line_total) == (product.id, 2, 5000, 4000, 10000)
    assert db.query(Payment).count() == 0


def test_la_vente_est_rattachee_a_la_boutique_et_ne_double_pas_le_stock(db):
    merchant, shop, product, order = _setup(db, "bridge-stock", qty=2)
    _advance(db, merchant, order)

    sale = db.query(Sale).one()
    op = db.query(ShopOperation).filter_by(entity_type="sale", entity_id=sale.id).one()
    assert op.shop_id == shop.id
    movements = db.query(StockMovement).filter_by(product_id=product.id).all()
    assert [(m.movement_type, m.quantity) for m in movements] == [("online_sale_out", -2)]
    db.expire_all()
    assert db.query(ShopInventory).filter_by(shop_id=shop.id).one().stock == 8


def test_payer_apres_la_remise_solde_la_vente(db):
    merchant, shop, product, order = _setup(db, "bridge-pay-after", qty=2)
    _advance(db, merchant, order)
    _pay(db, merchant, order)

    sale = db.query(Sale).one()
    assert (sale.paid_amount, sale.remaining_amount, sale.status) == (10000, 0, "paid")
    payment = db.query(Payment).one()
    assert (payment.sale_id, payment.amount, payment.channel) == (sale.id, 10000, "cash")
    assert db.query(PaymentAllocation).one().allocated_amount == 10000
    item = db.query(SaleItem).one()
    assert (item.paid_amount, item.remaining_amount, item.status) == (10000, 0, "paid")


def test_payee_avant_la_remise_la_vente_naît_payee(db):
    merchant, shop, product, order = _setup(db, "bridge-pay-before", qty=2)
    _advance(db, merchant, order, "ready")
    _pay(db, merchant, order)
    assert db.query(Sale).count() == 0  # rien tant que la commande n'est pas remise
    update_order_status(merchant_id=merchant.id, order_id=order.id, status="completed", db=db)

    sale = db.query(Sale).one()
    assert (sale.paid_amount, sale.remaining_amount, sale.status) == (10000, 0, "paid")
    assert db.query(Payment).one().amount == 10000


def test_rejouer_completion_et_paiement_ne_cree_rien_en_double(db):
    merchant, shop, product, order = _setup(db, "bridge-replay", qty=2)
    _advance(db, merchant, order)
    _pay(db, merchant, order)
    update_order_status(merchant_id=merchant.id, order_id=order.id, status="completed", db=db)
    _pay(db, merchant, order)

    assert db.query(Sale).count() == 1
    assert db.query(SaleItem).count() == 1
    assert db.query(Payment).count() == 1
    assert db.query(PaymentAllocation).count() == 1


def test_commande_non_terminee_ou_annulee_ne_cree_pas_de_vente(db):
    merchant, shop, product, order = _setup(db, "bridge-none", qty=2)
    _advance(db, merchant, order, "ready")
    _pay(db, merchant, order)
    assert db.query(Sale).count() == 0
    update_order_status(merchant_id=merchant.id, order_id=order.id, status="cancelled", db=db)
    assert db.query(Sale).count() == 0


def test_stock_insuffisant_refuse_la_completion_sans_vente(db):
    merchant, shop, product, order = _setup(db, "bridge-rollback", qty=2)
    _advance(db, merchant, order, "ready")
    db.query(ShopInventory).filter_by(shop_id=shop.id).one().stock = 1
    db.commit()
    with pytest.raises(ValueError, match="Stock boutique insuffisant"):
        update_order_status(merchant_id=merchant.id, order_id=order.id, status="completed", db=db)
    db.rollback()
    assert db.query(Sale).count() == 0


def test_la_vente_online_entre_dans_le_chiffre_d_affaires_du_shop(db):
    merchant, shop, product, order = _setup(db, "bridge-finance", qty=2)
    _advance(db, merchant, order)
    _pay(db, merchant, order)

    row = live_financial_metrics(db, merchant.id, shop.id)
    assert row["sales_total"] == 10000
    assert row["sales_paid"] == 10000
    assert row["cogs"] == 8000
    assert row["gross_margin"] == 2000
    assert row["receivables"] == 0


def test_la_creance_est_visible_tant_que_la_commande_n_est_pas_payee(db):
    merchant, shop, product, order = _setup(db, "bridge-receivable", qty=2)
    _advance(db, merchant, order)

    row = live_financial_metrics(db, merchant.id, shop.id)
    assert row["sales_total"] == 10000
    assert row["sales_paid"] == 0
    assert row["receivables"] == 10000


def test_numerotation_par_commercant(db):
    m1, _, _, o1 = _setup(db, "bridge-num-1", qty=1)
    m2, _, _, o2 = _setup(db, "bridge-num-2", qty=1)
    _advance(db, m1, o1)
    _advance(db, m2, o2)
    numbers = {s.merchant_id: s.sale_number for s in db.query(Sale)}
    assert numbers == {m1.id: 1, m2.id: 1}


@pytest.mark.parametrize("mode, daily", [("unlimited", None), ("daily", 5)])
def test_une_vente_sans_stock_suivi_entre_dans_les_chiffres_de_la_boutique(db, mode, daily):
    merchant, shop, product, order = _setup(db, f"bridge-{mode}", qty=2)
    pub = db.query(OnlineProductPublication).filter_by(product_id=product.id).one()
    pub.stock_mode, pub.daily_quantity = mode, daily
    db.commit()
    _advance(db, merchant, order)
    _pay(db, merchant, order)

    op = db.query(ShopOperation).filter_by(entity_type="sale").one()
    assert (op.shop_id, op.entity_id) == (shop.id, db.query(Sale).one().id)
    assert live_financial_metrics(db, merchant.id, shop.id)["sales_paid"] == 10000
    db.expire_all()
    assert db.query(ShopInventory).filter_by(shop_id=shop.id).one().stock == 10  # stock intact
    assert unattached_sales(db) == []


def test_sans_boutique_designee_la_vente_reste_signalee(db):
    merchant, shop, product, order = _setup(db, "bridge-ambig", qty=2)
    db.query(OnlineProductPublication).filter_by(product_id=product.id).one().stock_mode = "unlimited"
    db.add(Shop(merchant_id=merchant.id, name="Seconde", code="B"))
    db.commit()
    _advance(db, merchant, order)

    assert db.query(ShopOperation).filter_by(entity_type="sale").count() == 0
    assert [o.id for o, _ in unattached_sales(db)] == [order.id]
