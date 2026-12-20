"""T2 — Comptage d'inventaire : sessions, lignes, stock attendu à l'instant T, ajustement en delta.

Écrits AVANT le code. Règles du cahier des charges (claude/cdc-inventaire-avance.md) :
- une quantité comptée ne remplace jamais le stock : seul un ajustement APPROUVÉ, en delta,
  appliqué UNE SEULE fois, le modifie ;
- stock attendu = stock de l'instant du comptage (les ventes après le scan sont conservées,
  une vente hors ligne antérieure au scan mais synchronisée après est prise en compte) ;
- un produit non compté n'est jamais touché ;
- celui qui compte et celui qui approuve peuvent être la même personne : c'est tracé.
"""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.inventory_count import InventoryLine, InventorySession
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.services import inventory_count as ic
from app.services.shop_context_service import set_initial_shop_stock
from app.services.stock_ledger import apply_stock_movement

T0 = datetime(2026, 12, 17, 9, 0, 0)


def make_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def seed(db, stocks=(50,)):
    merchant = Merchant(whatsapp_number="22900000077", subscription_status="pilot")
    db.add(merchant)
    db.flush()
    shop = Shop(merchant_id=merchant.id, name="Centre", code="centre")
    other_shop = Shop(merchant_id=merchant.id, name="Nord", code="nord")
    db.add_all([shop, other_shop])
    db.flush()
    set_current_merchant(db, merchant.id)
    db.info["pwa_shop_id"] = shop.id
    db.info["pwa_user_id"] = None
    products = []
    for index, stock in enumerate(stocks):
        product = Product(
            merchant_id=merchant.id, name=f"Produit {index}", unit="unité",
            stock=0, threshold=0, price=500, purchase_price=300,
        )
        db.add(product)
        db.flush()
        set_initial_shop_stock(product, stock, db)
        products.append(product)
    db.commit()
    return merchant, shop, other_shop, products


def shop_stock(db, shop, product):
    return db.query(ShopInventory.stock).filter(
        ShopInventory.shop_id == shop.id, ShopInventory.product_id == product.id
    ).scalar()


def movements(db, product):
    return db.query(StockMovement).filter(StockMovement.product_id == product.id).order_by(StockMovement.id).all()


def sell(db, product, quantity, at):
    """Une vente de `quantity` unités survenue à l'instant `at` (heure de l'événement)."""
    apply_stock_movement(
        db, product, -quantity, movement_type="sale_out", reference_type="sale",
        reference_id=900 + quantity, occurred_at=at,
    )
    db.commit()


def test_movement_records_shop_author_and_event_time():
    db = make_db()
    merchant, shop, _, (product,) = seed(db)
    sell(db, product, 3, T0 + timedelta(minutes=5))
    (movement,) = movements(db, product)
    assert movement.shop_id == shop.id
    assert movement.occurred_at == T0 + timedelta(minutes=5)


def test_idempotency_key_prevents_a_second_movement():
    db = make_db()
    merchant, shop, _, (product,) = seed(db)
    first = apply_stock_movement(
        db, product, -2, movement_type="sale_out", reference_type="sale", reference_id=1,
        idempotency_key="offline-abc",
    )
    again = apply_stock_movement(
        db, product, -2, movement_type="sale_out", reference_type="sale", reference_id=1,
        idempotency_key="offline-abc",
    )
    db.commit()
    assert first.delta == -2 and again.delta == 0
    assert again.movement.id == first.movement.id
    assert shop_stock(db, shop, product) == 48
    assert len(movements(db, product)) == 1


def test_cola_case_expected_47_variance_minus_2():
    """Stock 50 à 09:00, vente de 3 à 09:05, compté 45 à 09:10 : attendu 47, écart -2 (et non -5)."""
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", mode="staff", product_ids=[product.id], created_by=7, now=T0)
    sell(db, product, 3, T0 + timedelta(minutes=5))
    ic.record_count(db, session.id, product.id, 45, counted_by=7, counted_at=T0 + timedelta(minutes=10))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    assert line.expected_qty == 47
    assert line.variance == -2
    assert line.status == "review"


def test_counting_never_changes_stock_before_approval():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 10, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    db.commit()
    assert shop_stock(db, shop, product) == 50
    assert movements(db, product) == []
    with pytest.raises(ValueError):
        ic.apply_session(db, session.id, applied_by=1)   # la ligne n'est pas approuvée
    assert shop_stock(db, shop, product) == 50


def test_approved_variance_is_applied_as_a_delta_and_keeps_later_sales():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 45, counted_by=7, counted_at=T0 + timedelta(minutes=10))
    sell(db, product, 3, T0 + timedelta(minutes=5))      # avant le scan
    sell(db, product, 1, T0 + timedelta(minutes=20))     # APRÈS le scan : doit être conservée
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    assert line.expected_qty == 47
    ic.review_line(db, line.id, approve=True, reviewer_id=1, reason="casse")
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    assert shop_stock(db, shop, product) == 50 - 3 - 1 - 2   # 44 = compté 45 - la vente d'après
    adjustment = movements(db, product)[-1]
    assert adjustment.movement_type == "inventory_count_adjustment"
    assert adjustment.quantity == -2
    assert adjustment.shop_id == shop.id
    assert adjustment.reference_type == "inventory_line"
    assert adjustment.reference_id == line.id


def test_late_synced_sale_before_the_scan_is_taken_into_account():
    """Vente faite à 09:00 mais synchronisée après le scan de 09:10 : l'attendu doit l'inclure."""
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 49, counted_by=7, counted_at=T0 + timedelta(minutes=10))
    sell(db, product, 1, T0)                              # synchronisée APRÈS le comptage
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    assert line.expected_qty == 49
    assert line.variance == 0
    assert line.status == "matched"
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    assert shop_stock(db, shop, product) == 49
    assert [m.movement_type for m in movements(db, product)] == ["sale_out"]   # aucun ajustement


def test_apply_twice_creates_a_single_adjustment():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 48, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(db, line.id, approve=True, reviewer_id=1, reason="erreur de saisie")
    ic.apply_session(db, session.id, applied_by=1)
    ic.apply_session(db, session.id, applied_by=1)        # rejeu (double clic, retry réseau)
    db.commit()
    assert shop_stock(db, shop, product) == 48
    assert len([m for m in movements(db, product) if m.movement_type == "inventory_count_adjustment"]) == 1


def test_rejected_line_changes_nothing():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 40, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(db, line.id, approve=False, reviewer_id=1, reason="à recompter")
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    assert shop_stock(db, shop, product) == 50
    assert movements(db, product) == []


def test_partial_count_leaves_other_products_and_uncounted_lines_untouched():
    db = make_db()
    merchant, shop, _, (a, b, c) = seed(db, stocks=(50, 30, 20))
    session = ic.create_session(db, kind="partial", product_ids=[a.id, b.id], created_by=7, now=T0)
    ic.record_count(db, session.id, a.id, 45, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    # b n'est pas compté ; c n'est pas dans le périmètre
    ic.reconcile(db, session.id)
    line_a = db.query(InventoryLine).filter_by(session_id=session.id, product_id=a.id).one()
    ic.review_line(db, line_a.id, approve=True, reviewer_id=1, reason="casse")
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    assert shop_stock(db, shop, a) == 45
    assert shop_stock(db, shop, b) == 30      # jamais ramené à zéro
    assert shop_stock(db, shop, c) == 20
    assert movements(db, b) == [] and movements(db, c) == []
    line_b = db.query(InventoryLine).filter_by(session_id=session.id, product_id=b.id).one()
    assert line_b.status == "pending"


def test_skipped_and_not_found_lines_do_not_move_stock():
    db = make_db()
    merchant, shop, _, (a, b) = seed(db, stocks=(50, 30))
    session = ic.create_session(db, kind="daily", product_ids=[a.id, b.id], created_by=7, now=T0)
    ic.record_count(db, session.id, a.id, None, counted_by=7, status="skipped", reason="pas le temps")
    ic.record_count(db, session.id, b.id, None, counted_by=7, status="not_found", reason="introuvable")
    ic.reconcile(db, session.id)
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    assert shop_stock(db, shop, a) == 50 and shop_stock(db, shop, b) == 30
    assert movements(db, a) == [] and movements(db, b) == []


def test_same_person_counting_and_approving_is_traced():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", mode="alone", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 49, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(db, line.id, approve=True, reviewer_id=7, reason="usage personnel")
    ic.apply_session(db, session.id, applied_by=7)
    db.commit()
    db.refresh(session)
    assert session.self_approved is True


def test_different_approver_is_not_self_approved():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", mode="staff", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 49, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(db, line.id, approve=True, reviewer_id=1, reason="casse")
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    db.refresh(session)
    assert session.self_approved is False


def test_variance_is_valued_at_the_last_purchase_price():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 46, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    assert line.unit_cost == 300
    assert line.variance_value == -4 * 300


def test_session_of_another_shop_cannot_be_applied():
    db = make_db()
    merchant, shop, other_shop, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 49, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    db.commit()
    db.info["pwa_shop_id"] = other_shop.id
    with pytest.raises(ValueError):
        ic.apply_session(db, session.id, applied_by=1)
    with pytest.raises(ValueError):
        ic.record_count(db, session.id, product.id, 1, counted_by=7)


def test_session_of_another_merchant_is_invisible():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    db.commit()
    other = Merchant(whatsapp_number="22900000078", subscription_status="pilot")
    db.add(other)
    db.flush()
    set_current_merchant(db, other.id)
    with pytest.raises(ValueError):
        ic.record_count(db, session.id, product.id, 1, counted_by=7)


def test_apply_is_atomic_when_stock_would_become_negative():
    """Si après le scan il s'est vendu plus que ce qui a été compté, rien n'est appliqué."""
    db = make_db()
    merchant, shop, _, (a, b) = seed(db, stocks=(10, 10))
    session = ic.create_session(db, kind="daily", product_ids=[a.id, b.id], created_by=7, now=T0)
    ic.record_count(db, session.id, a.id, 1, counted_by=7, counted_at=T0 + timedelta(minutes=1))   # écart -9
    ic.record_count(db, session.id, b.id, 9, counted_by=7, counted_at=T0 + timedelta(minutes=1))   # écart -1
    sell(db, a, 5, T0 + timedelta(minutes=30))          # il ne reste que 5 : -9 est impossible
    ic.reconcile(db, session.id)
    for line in db.query(InventoryLine).filter_by(session_id=session.id).all():
        ic.review_line(db, line.id, approve=True, reviewer_id=1, reason="casse")
    db.commit()
    stock_a, stock_b = shop_stock(db, shop, a), shop_stock(db, shop, b)
    with pytest.raises(ValueError):
        ic.apply_session(db, session.id, applied_by=1)
    db.rollback()
    assert shop_stock(db, shop, a) == stock_a and shop_stock(db, shop, b) == stock_b
    assert [m for m in movements(db, b) if m.movement_type == "inventory_count_adjustment"] == []


def test_baseline_session_marks_products_as_counted():
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="baseline", mode="alone", blind=False, product_ids=[product.id], created_by=7, now=T0)
    ic.record_count(db, session.id, product.id, 50, counted_by=7, counted_at=T0 + timedelta(minutes=1))
    ic.reconcile(db, session.id)
    ic.apply_session(db, session.id, applied_by=7)
    db.commit()
    inventory = db.query(ShopInventory).filter_by(shop_id=shop.id, product_id=product.id).one()
    assert inventory.last_counted_at is not None


def test_stock_invariant_still_holds_after_an_adjustment():
    """stock = stock initial + somme des mouvements, ajustements de comptage compris."""
    db = make_db()
    merchant, shop, _, (product,) = seed(db, stocks=(50,))
    session = ic.create_session(db, kind="daily", product_ids=[product.id], created_by=7, now=T0)
    sell(db, product, 3, T0 + timedelta(minutes=5))
    ic.record_count(db, session.id, product.id, 45, counted_by=7, counted_at=T0 + timedelta(minutes=10))
    ic.reconcile(db, session.id)
    line = db.query(InventoryLine).filter_by(session_id=session.id).one()
    ic.review_line(db, line.id, approve=True, reviewer_id=1, reason="casse")
    ic.apply_session(db, session.id, applied_by=1)
    db.commit()
    initial = db.query(ShopInventory.initial_stock).filter_by(shop_id=shop.id, product_id=product.id).scalar()
    total = db.query(func.coalesce(func.sum(StockMovement.quantity), 0)).filter(StockMovement.product_id == product.id).scalar()
    assert shop_stock(db, shop, product) == initial + total
