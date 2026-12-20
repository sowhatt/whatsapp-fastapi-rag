"""Historique ligne à ligne des mouvements de stock (lecture seule, par boutique)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from app.services.stock_history_service import get_stock_history


def make_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def seed(db, number="229-history"):
    merchant = Merchant(whatsapp_number=number, subscription_status="pilot")
    db.add(merchant); db.flush()
    shop_a = Shop(merchant_id=merchant.id, name="Centre", code=f"{number}-a")
    shop_b = Shop(merchant_id=merchant.id, name="Nord", code=f"{number}-b")
    db.add_all([shop_a, shop_b]); db.flush()
    product = Product(merchant_id=merchant.id, name="Nivea", unit="Unité", stock=0,
                      threshold=2, purchase_price=2000, price=3000)
    db.add(product); db.flush()
    db.add(ShopInventory(merchant_id=merchant.id, shop_id=shop_a.id, product_id=product.id,
                         stock=10, threshold=2, initial_stock=15))
    db.add(ShopInventory(merchant_id=merchant.id, shop_id=shop_b.id, product_id=product.id,
                         stock=5, threshold=1))
    db.commit()
    return merchant, shop_a, shop_b, product


def movement(db, merchant, shop, product, kind, qty, ref_type, ref_id, note=None, via_sale=None):
    row = StockMovement(merchant_id=merchant.id, product_id=product.id, movement_type=kind,
                        quantity=qty, reference_type=ref_type, reference_id=ref_id, note=note)
    db.add(row); db.flush()
    if via_sale is not None:
        db.add(ShopOperation(merchant_id=merchant.id, shop_id=shop.id,
                             entity_type="sale", entity_id=via_sale))
    else:
        db.add(ShopOperation(merchant_id=merchant.id, shop_id=shop.id,
                             entity_type="stock_movement", entity_id=row.id))
    db.commit()
    return row


def test_historique_ligne_a_ligne_avec_solde_et_libelles():
    db = make_db()
    merchant, shop_a, _, product = seed(db)
    sale = Sale(merchant_id=merchant.id, sale_number=7, total_amount=3000, paid_amount=3000,
                remaining_amount=0, status="paid")
    db.add(sale); db.commit()
    movement(db, merchant, shop_a, product, "sale_out", -1, "sale", sale.id, via_sale=sale.id)
    movement(db, merchant, shop_a, product, "online_sale_out", -2, "online_order", 99,
             note="Commande Online WO-ABC (boutique 1)")
    movement(db, merchant, shop_a, product, "inventory_adjustment", -2, "inventory", 1)

    history = get_stock_history(merchant_id=merchant.id, shop_id=shop_a.id,
                                product_id=product.id, db=db)
    assert history.initial_stock == 15 and history.initial_stock_source == "declared"
    assert history.current_stock == 10 and history.net_movements == -5 and history.gap == 0
    assert history.total_lines == 3
    # du plus récent au plus ancien, solde cumulé à chaque ligne
    assert [(l.label, l.quantity, l.balance_after) for l in history.lines] == [
        ("Ajustement", -2, 10), ("Vente Online", -2, 12), ("Vente comptoir", -1, 14)]
    assert history.lines[2].reference_label == "Vente n°7"
    assert history.lines[1].note == "Commande Online WO-ABC (boutique 1)"


def test_un_ecart_est_visible_quand_le_stock_ne_retombe_pas():
    db = make_db()
    merchant, shop_a, _, product = seed(db, "229-history-gap")
    movement(db, merchant, shop_a, product, "online_sale_out", -2, "online_order", 5)
    history = get_stock_history(merchant_id=merchant.id, shop_id=shop_a.id,
                                product_id=product.id, db=db)
    assert history.gap == -3  # 10 en stock, 15 - 2 = 13 attendu


def test_stock_initial_reconstruit_quand_non_declare():
    db = make_db()
    merchant, _, shop_b, product = seed(db, "229-history-recon")
    movement(db, merchant, shop_b, product, "purchase_in", 5, "purchase", 1)
    history = get_stock_history(merchant_id=merchant.id, shop_id=shop_b.id,
                                product_id=product.id, db=db)
    assert (history.initial_stock, history.initial_stock_source, history.gap) == (0, "reconstructed", 0)


def test_isolation_par_boutique():
    db = make_db()
    merchant, shop_a, shop_b, product = seed(db, "229-history-iso")
    movement(db, merchant, shop_a, product, "online_sale_out", -2, "online_order", 5)
    history_b = get_stock_history(merchant_id=merchant.id, shop_id=shop_b.id,
                                  product_id=product.id, db=db)
    assert history_b.total_lines == 0 and history_b.lines == []


def test_isolation_entre_commercants():
    db = make_db()
    merchant, shop_a, _, product = seed(db, "229-history-m1")
    other, _, _, _ = seed(db, "229-history-m2")
    assert get_stock_history(merchant_id=other.id, shop_id=shop_a.id,
                             product_id=product.id, db=db) is None


def test_annulation_de_vente_a_son_libelle():
    db = make_db()
    merchant, shop_a, _, product = seed(db, "229-history-cancel")
    movement(db, merchant, shop_a, product, "sale_out", -2, "other", 1)
    movement(db, merchant, shop_a, product, "sale_cancel_reversal", 2, "other", 1)
    history = get_stock_history(merchant_id=merchant.id, shop_id=shop_a.id,
                                product_id=product.id, db=db)
    assert [l.label for l in history.lines] == ["Annulation de vente", "Vente comptoir"]


def test_limite_de_lignes_garde_le_total():
    db = make_db()
    merchant, shop_a, _, product = seed(db, "229-history-limit")
    for i in range(5):
        movement(db, merchant, shop_a, product, "purchase_in", 1, "purchase", i + 1)
    history = get_stock_history(merchant_id=merchant.id, shop_id=shop_a.id,
                                product_id=product.id, db=db, limit=2)
    assert history.total_lines == 5 and len(history.lines) == 2
