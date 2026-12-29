"""Vente au détail du Shop (sac, kg, demi-kg) vue par les boutiques en ligne."""
import pytest
from sqlalchemy import text

from app.domains.core.public.detail_links import DetailLink, family_available
from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.catalog_service import publish_product
from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.internal.order_service import update_order_status
from app.domains.online.internal.stock_policy import online_available_stock, stock_left_by_product
from app.domains.online.internal.store_service import get_or_create_store
from app.domains.online.public.cart import create_cart, set_cart_item
from app.domains.online.public.checkout import checkout_cart
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale_item import SaleItem
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from tests.test_online_shop_stock_settlement import _advance, db  # noqa: F401

TABLE = """CREATE TABLE IF NOT EXISTS product_detail_links (id INTEGER PRIMARY KEY, merchant_id INTEGER NOT NULL,
    parent_product_id INTEGER NOT NULL, product_id INTEGER NOT NULL UNIQUE, units_per_parent INTEGER NOT NULL)"""


def rice(db, number="riz", *, sacks=3, kilos=0, halves=0, with_shop=True, links=True, kg_row=True, table=True):  # noqa: F811
    merchant = Merchant(whatsapp_number=number, shop_name=f"Boutique {number}")
    db.add(merchant); db.commit()
    shop = None
    if with_shop:
        shop = Shop(merchant_id=merchant.id, name="Principale", code="A")
        db.add(shop); db.commit()
    products = []
    for name, unit, price, cost, stock in (("Riz", "sac", 22000, 18000, sacks), ("Riz (kg)", "kg", 500, 360, kilos),
                                           ("Riz (demi-kg)", "demi-kg", 275, 180, halves)):
        product = Product(merchant_id=merchant.id, name=name, unit=unit, price=price, purchase_price=cost,
                          stock=0 if with_shop else stock, threshold=0)
        db.add(product); db.commit()
        if with_shop and (kg_row or unit != "kg"):
            db.add(ShopInventory(merchant_id=merchant.id, shop_id=shop.id, product_id=product.id, stock=stock))
        products.append(product)
    store = get_or_create_store(merchant_id=merchant.id, db=db)
    for product in products:
        publish_product(merchant_id=merchant.id, product_id=product.id, db=db)
    if links:
        if table:
            db.execute(text(TABLE))
        for index, units in ((0, 50), (1, 2)):
            db.execute(text("INSERT INTO product_detail_links (id, merchant_id, parent_product_id, product_id, "
                            "units_per_parent) VALUES (:i, :m, :a, :b, :u)"),
                       {"i": products[index + 1].id, "m": merchant.id, "a": products[index].id,
                        "b": products[index + 1].id, "u": units})
    db.commit()
    return merchant, shop, products, store


def order(db, store, lines):  # noqa: F811
    cart = create_cart(slug=store.slug, db=db)
    for product, quantity in lines:
        set_cart_item(slug=store.slug, token=cart["token"], product_id=product.id, quantity=quantity, db=db)
    result = checkout_cart(slug=store.slug, token=cart["token"], customer_name="Client", customer_phone="+2290002",
                           delivery_mode="pickup", delivery_address=None, notes=None, db=db)
    return db.query(OnlineOrder).filter(OnlineOrder.id == result["id"]).one()


def available(db, merchant, products):  # noqa: F811
    db.expire_all()
    one_by_one = [online_available_stock(product=p, db=db) for p in products]
    listed = stock_left_by_product(merchant_id=merchant.id, db=db)
    assert [listed[p.id] for p in products] == one_by_one  # la liste et la vente disent la même chose
    return one_by_one


def shelf(db, products):  # noqa: F811
    db.expire_all()
    rows = {r.product_id: r.stock for r in db.query(ShopInventory)}
    return [rows.get(p.id) for p in products]


def test_les_kilos_des_sacs_fermes_sont_vendables(db):  # noqa: F811
    merchant, _, products, _ = rice(db, sacks=5, kilos=47, halves=1)
    assert available(db, merchant, products) == [5, 297, 595]


def test_sans_la_table_du_shop_rien_ne_change(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=5, kilos=4, links=False)
    assert available(db, merchant, products) == [5, 4, 0]
    _advance(db, merchant, order(db, store, [(products[1], 3)]), "completed")
    assert shelf(db, products) == [5, 1, 0]


def test_une_commande_au_kilo_retient_les_sacs_puis_les_ouvre(db):  # noqa: F811
    merchant, shop, products, store = rice(db, sacks=3)
    placed = order(db, store, [(products[1], 60), (products[2], 1)])
    # 60 kg réservés = 2 sacs à ouvrir ; il reste 1 sac entier et 40 kg moins un demi-kilo.
    assert available(db, merchant, products) == [1, 89, 179]
    with pytest.raises(ValueError, match="insuffisant"):
        order(db, store, [(products[0], 2)])
    db.rollback()

    _advance(db, merchant, placed, "completed")
    assert shelf(db, products) == [1, 39, 1]
    assert available(db, merchant, products) == [1, 89, 179]
    moves = db.query(StockMovement).order_by(StockMovement.id).all()
    names = {p.id: p.unit for p in products}
    assert [(names[m.product_id], m.movement_type, m.quantity) for m in moves] == [
        ("sac", "detail_open_out", -2), ("kg", "detail_open_in", 100), ("kg", "online_sale_out", -60),
        ("kg", "detail_open_out", -1), ("demi-kg", "detail_open_in", 2), ("demi-kg", "online_sale_out", -1)]
    assert moves[0].note == "Ouverture : 2 sac de Riz → 100 kg"
    linked = {o.entity_id for o in db.query(ShopOperation).filter_by(entity_type="stock_movement", shop_id=shop.id)}
    assert linked == {m.id for m in moves}
    assert [i.unit_cost_snapshot for i in db.query(SaleItem).order_by(SaleItem.id)] == [360, 180]

    update_order_status(merchant_id=merchant.id, order_id=placed.id, status="completed", db=db)
    assert shelf(db, products) == [1, 39, 1]


def test_un_kilo_jamais_mis_en_stock_se_vend_quand_meme(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=1, kg_row=False)
    _advance(db, merchant, order(db, store, [(products[2], 3)]), "completed")
    assert shelf(db, products) == [0, 48, 1]


def test_un_sac_commande_retire_ses_kilos(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=2, kilos=10)
    order(db, store, [(products[0], 1)])
    assert available(db, merchant, products) == [1, 60, 120]


def test_sac_vendu_au_comptoir_entre_temps_la_remise_est_refusee(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=1)
    placed = order(db, store, [(products[1], 20)])
    _advance(db, merchant, placed, "ready")
    db.query(ShopInventory).filter_by(product_id=products[0].id).one().stock = 0
    db.commit()
    with pytest.raises(ValueError, match=r"Stock boutique insuffisant pour Riz \(kg\) : 0 en stock, 20 à sortir"):
        update_order_status(merchant_id=merchant.id, order_id=placed.id, status="completed", db=db)
    db.rollback()
    assert shelf(db, products) == [0, 0, 0]
    assert db.query(StockMovement).count() == 0


def test_sans_boutique_du_shop(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=2, with_shop=False)
    _advance(db, merchant, order(db, store, [(products[1], 70)]), "completed")
    db.expire_all()
    assert [p.stock for p in products] == [0, 30, 0]


def test_quantite_du_jour_au_kilo_ne_retient_pas_les_sacs(db):  # noqa: F811
    merchant, _, products, store = rice(db, sacks=2)
    row = db.query(OnlineProductPublication).filter_by(product_id=products[1].id).one()
    row.stock_mode, row.daily_quantity = "daily", 30
    db.commit()
    _advance(db, merchant, order(db, store, [(products[1], 20)]), "confirmed")
    assert available(db, merchant, products) == [2, 10, 200]


def test_reservations_superieures_au_stock_ne_donnent_jamais_de_negatif():
    links = {2: DetailLink(1, 1, 50)}
    assert family_available(2, levels={1: 1, 2: 0}, held={2: 80}, links=links) == 0
    assert family_available(1, levels={1: 1, 2: 0}, held={2: 80}, links=links) == 0


def test_un_autre_commercant_ne_voit_pas_ces_liens(db):  # noqa: F811
    rice(db, "a", sacks=2)
    merchant, _, products, _ = rice(db, "b", sacks=2, links=False)
    assert available(db, merchant, products) == [2, 0, 0]
