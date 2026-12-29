"""Vente au sac et au kilo : un seul stock, anciennes ventes intactes."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale_item import SaleItem
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.routers.products import list_products, open_parent, sell_as_detail, unlink_detail, update_detail
from app.routers.sales import cancel_sale, create_sale
from app.schemas.cancel_sale import CancelSalePayload
from app.schemas.product import ProductDetailCreate, ProductDetailOpen, ProductDetailUpdate
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services.shop_context_service import set_initial_shop_stock
from app.services.stock_ledger import set_stock_level


@pytest.fixture()
def shop():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number="22900000001", subscription_status="pilot")
    db.add(merchant)
    db.flush()
    place = Shop(merchant_id=merchant.id, name="Centre", code="centre")
    db.add(place)
    db.flush()
    set_current_merchant(db, merchant.id)
    db.info["pwa_shop_id"] = place.id
    sac = Product(merchant_id=merchant.id, name="Riz (sac)", unit="sac", stock=0, price=25000, purchase_price=20000)
    db.add(sac)
    db.flush()
    set_initial_shop_stock(sac, 3, db)
    db.commit()
    return db, place, sac


def stock(db, product):
    return db.query(ShopInventory.stock).filter(ShopInventory.product_id == product.id).scalar()


def sell(db, *lines):
    items = [SaleItemCreate(product_id=p.id, quantity=q) for p, q in lines]
    total = sum(p.price * q for p, q in lines)
    return create_sale(SaleCreate(items=items, paid_amount=total), db, None)


def detail(db, sac, **kw):
    values = {"unit": "kg", "units_per_parent": 50, "price": 550, "half_price": 300, **kw}
    ids = [p.id for p in sell_as_detail(sac.id, ProductDetailCreate(**values), db, None)]
    return [db.get(Product, i) for i in ids]


def ledger_ok(db, product, initial=0):
    moved = db.query(func.coalesce(func.sum(StockMovement.quantity), 0)).filter(
        StockMovement.product_id == product.id).scalar()
    return stock(db, product) == initial + moved


def test_vendre_au_kilo_ouvre_un_sac(shop):
    db, _place, sac = shop
    kg, demi = detail(db, sac)
    assert (kg.name, demi.name, kg.purchase_price, demi.purchase_price) == ("Riz (kg)", "Riz (demi-kg)", 400, 200)
    assert (stock(db, sac), stock(db, kg)) == (3, 0), "créer le détail ne bouge aucun stock"
    sell(db, (kg, 10))
    assert (stock(db, sac), stock(db, kg)) == (2, 40)
    sell(db, (kg, 40))
    assert (stock(db, sac), stock(db, kg)) == (2, 0), "aucun sac ouvert pour rien"
    assert ledger_ok(db, sac, 3) and ledger_ok(db, kg)


def test_un_kilo_et_demi(shop):
    db, _place, sac = shop
    kg, demi = detail(db, sac)
    sale = sell(db, (kg, 1), (demi, 1))
    assert sale.total_amount == 850
    assert (stock(db, sac), stock(db, kg), stock(db, demi)) == (2, 48, 1)
    assert all(ledger_ok(db, p, i) for p, i in ((sac, 3), (kg, 0), (demi, 0)))
    costs = [i.unit_cost_snapshot for i in db.query(SaleItem).order_by(SaleItem.id)]
    assert costs == [400, 200]


def test_demi_kilo_seul_ouvre_en_cascade(shop):
    db, _place, sac = shop
    kg, demi = detail(db, sac)
    sell(db, (demi, 1))
    assert (stock(db, sac), stock(db, kg), stock(db, demi)) == (2, 49, 1)


def test_on_ne_vend_pas_deux_fois_le_meme_sac(shop):
    db, _place, sac = shop
    kg, _demi = detail(db, sac)
    with pytest.raises(HTTPException) as refused:
        sell(db, (sac, 2), (kg, 60))
    assert refused.value.status_code == 400
    db.rollback()
    assert (stock(db, sac), stock(db, kg)) == (3, 0)
    sell(db, (kg, 60), (sac, 1))
    assert (stock(db, sac), stock(db, kg)) == (0, 40)
    with pytest.raises(HTTPException):
        sell(db, (kg, 41))


def test_annulation_rend_les_kilos_et_ventes_passees_intactes(shop):
    db, _place, sac = shop
    before = sell(db, (sac, 1))
    kg, _demi = detail(db, sac)
    line = db.query(SaleItem).filter(SaleItem.sale_id == before.id).one()
    assert (line.quantity, line.unit_price, line.line_total, line.product_id) == (1, 25000, 25000, sac.id)
    sale = sell(db, (kg, 10))
    cancel_sale(sale.id, CancelSalePayload(reason="erreur de saisie"), db, None)
    assert (stock(db, sac), stock(db, kg)) == (1, 50)


def test_un_comptage_n_ouvre_jamais_un_sac(shop):
    db, _place, sac = shop
    kg, _demi = detail(db, sac)
    open_parent(kg.id, ProductDetailOpen(count=1), db, None)
    set_stock_level(db, kg, 20)
    db.commit()
    assert (stock(db, sac), stock(db, kg)) == (2, 20)


def test_vue_catalogue(shop):
    db, place, sac = shop
    kg, demi = detail(db, sac)
    seen = {p.id: p for p in list_products(None, db, None)}
    assert (seen[kg.id].sellable_stock, seen[demi.id].sellable_stock, seen[sac.id].sellable_stock) == (150, 300, 3)
    assert (getattr(seen[kg.id], "detail_parent_id", None), seen[kg.id].detail_units, getattr(seen[sac.id], "detail_parent_id", None)) == (sac.id, 50, None)


def test_relier_une_fiche_existante_corriger_puis_separer(shop):
    db, _place, sac = shop
    kilo = Product(merchant_id=sac.merchant_id, name="Riz au kilo", unit="kg", stock=0, price=600, purchase_price=0)
    db.add(kilo)
    db.flush()
    set_initial_shop_stock(kilo, 7, db)
    db.commit()
    detail(db, sac, existing_product_id=kilo.id, half_price=None)
    assert (stock(db, kilo), db.get(Product, kilo.id).purchase_price) == (7, 400)
    with pytest.raises(HTTPException):
        detail(db, kilo, existing_product_id=sac.id, half_price=None)
    db.rollback()
    update_detail(kilo.id, ProductDetailUpdate(units_per_parent=25), db, None)
    sell(db, (kilo, 8))
    assert (stock(db, sac), stock(db, kilo)) == (2, 24)
    unlink_detail(kilo.id, db, None)
    with pytest.raises(HTTPException):
        sell(db, (kilo, 25))


def test_produit_d_un_autre_commercant_refuse(shop):
    db, _place, sac = shop
    other = Merchant(whatsapp_number="22900000002", subscription_status="pilot")
    db.add(other)
    db.commit()
    set_current_merchant(db, other.id)
    with pytest.raises(HTTPException) as refused:
        detail(db, sac)
    assert refused.value.status_code == 404
