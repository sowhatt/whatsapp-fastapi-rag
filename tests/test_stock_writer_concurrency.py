"""T1 — Écrivain unique du stock : tests de concurrence et de cohérence du journal.

Ces tests décrivent le comportement attendu AVANT la refonte (tests d'abord).
Ils exigent PostgreSQL : SQLite ignore les verrous de ligne (SELECT ... FOR UPDATE).

Invariant central : pour un produit d'une boutique,
    stock courant == stock initial + somme des mouvements du journal.
Si cette égalité casse, un écart est invisible dans Stock 360 et l'inventaire
ne peut plus distinguer une erreur de comptage d'un vol.
"""
import os
import random
import threading
import time
from datetime import datetime

import pytest
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.db.tenant import set_current_merchant
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.routers.products import update_product
from app.routers.sales import cancel_sale, create_sale
from app.schemas.cancel_sale import CancelSalePayload
from app.schemas.product import ProductUpdate
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services.shop_context_service import (
    adjust_stock,
    record_shop_operation,
    set_initial_shop_stock,
)

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"), reason="PostgreSQL requis"
)

INITIAL_STOCK = 10


@pytest.fixture()
def env():
    engine = create_engine(DATABASE_URL)
    Session = sessionmaker(bind=engine)

    def open_session():
        db = Session()
        set_current_merchant(db, ctx["merchant_id"])
        db.info["pwa_shop_id"] = ctx["shop_id"]
        return db

    setup = Session()
    merchant = Merchant(
        whatsapp_number=f"2299{random.randint(1000000, 9999999)}",
        subscription_status="pilot",
    )
    setup.add(merchant)
    setup.flush()
    shop = Shop(merchant_id=merchant.id, name="Centre", code=f"c{merchant.id}")
    setup.add(shop)
    setup.flush()
    customer = Customer(merchant_id=merchant.id, name="Awa", phone="2291", debt=0)
    setup.add(customer)
    set_current_merchant(setup, merchant.id)
    setup.info["pwa_shop_id"] = shop.id
    product = Product(
        merchant_id=merchant.id, name="Coca 33cl", unit="bouteille", stock=0,
        threshold=0, price=500, purchase_price=300, created_at=datetime.utcnow(),
    )
    setup.add(product)
    setup.flush()
    set_initial_shop_stock(product, INITIAL_STOCK, setup)
    setup.commit()
    ctx = {
        "merchant_id": merchant.id, "shop_id": shop.id,
        "customer_id": customer.id, "product_id": product.id,
    }
    setup.close()

    def sale_payload(quantity=1, offline_sale_id=None):
        return SaleCreate(
            customer_id=ctx["customer_id"],
            items=[SaleItemCreate(product_id=ctx["product_id"], quantity=quantity)],
            paid_amount=500 * quantity,
            payment_channel="cash",
            offline_sale_id=offline_sale_id,
        )

    def snapshot():
        """Stock courant, stock initial et somme du journal, relus à neuf."""
        db = open_session()
        try:
            inv = (
                db.query(ShopInventory)
                .filter_by(shop_id=ctx["shop_id"], product_id=ctx["product_id"])
                .one()
            )
            journal = (
                db.query(func.coalesce(func.sum(StockMovement.quantity), 0))
                .filter(StockMovement.product_id == ctx["product_id"])
                .scalar()
            )
            return int(inv.stock), int(inv.initial_stock or 0), int(journal)
        finally:
            db.close()

    return {"ctx": ctx, "open": open_session, "payload": sale_payload, "snapshot": snapshot}


def _run_in_threads(jobs):
    """Lance les jobs ensemble (barrière) ; renvoie [(ok, résultat_ou_erreur)]."""
    barrier = threading.Barrier(len(jobs))
    results = [None] * len(jobs)

    def worker(i, job):
        try:
            barrier.wait(timeout=10)
            results[i] = (True, job())
        except Exception as exc:  # noqa: BLE001 — on compte les refus
            results[i] = (False, exc)

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


# --------------------------------------------------------------------------
# 1. Deux ventes simultanées sur le dernier article : une seule doit passer.
# --------------------------------------------------------------------------
def test_deux_ventes_simultanees_sur_le_dernier_article(env):
    db = env["open"]()
    product = db.get(Product, env["ctx"]["product_id"])
    adjust_stock(product, -(INITIAL_STOCK - 1), db)  # reste 1 bouteille
    setup_movement = StockMovement(  # montage journalisé, pour garder l'invariant exact
        merchant_id=env["ctx"]["merchant_id"], product_id=product.id,
        movement_type="inventory_adjustment", quantity=-(INITIAL_STOCK - 1),
        reference_type="inventory_adjustment", reference_id=product.id,
    )
    db.add(setup_movement)
    db.flush()
    record_shop_operation("stock_movement", setup_movement.id, db)
    db.commit()
    db.close()

    def vendre():
        session = env["open"]()
        try:
            return create_sale(env["payload"](1), session)
        finally:
            session.close()

    results = _run_in_threads([vendre, vendre])

    assert sum(1 for ok, _ in results if ok) == 1, "une seule vente doit réussir"
    stock, initial, journal = env["snapshot"]()
    assert stock == 0, "jamais de stock négatif"
    assert stock == initial + journal, "stock = initial + journal"


# --------------------------------------------------------------------------
# 2. Une correction depuis la fiche produit pendant une vente ne doit pas
#    effacer la vente : le journal doit rester égal au stock.
#    Ce test échoue aujourd'hui : la correction calcule son écart sur une
#    lecture faite AVANT le verrou, puis remplace la valeur (SET).
# --------------------------------------------------------------------------
def test_correction_fiche_produit_pendant_une_vente_garde_le_journal_coherent(env):
    a = env["open"]()
    product_a = a.get(Product, env["ctx"]["product_id"])
    adjust_stock(product_a, -1, a)  # la vente de A tient le verrou, sans commit
    movement = StockMovement(
        merchant_id=env["ctx"]["merchant_id"], product_id=product_a.id,
        movement_type="sale_out", quantity=-1, reference_type="sale", reference_id=0,
    )
    a.add(movement)
    a.flush()
    record_shop_operation("stock_movement", movement.id, a)

    outcome = {}

    def corriger():
        b = env["open"]()
        try:
            update_product(
                env["ctx"]["product_id"], ProductUpdate(stock=INITIAL_STOCK + 2),
                db=b, _allowed=None,
            )
            outcome["ok"] = True
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc
        finally:
            b.close()

    thread = threading.Thread(target=corriger)
    thread.start()
    time.sleep(0.8)  # B a lu l'ancien stock et attend le verrou de A
    a.commit()
    a.close()
    thread.join(timeout=15)

    assert "error" not in outcome, outcome.get("error")
    stock, initial, journal = env["snapshot"]()
    assert stock == initial + journal, (
        f"journal incohérent : stock={stock}, initial={initial}, mouvements={journal}"
    )


# --------------------------------------------------------------------------
# 3. La même vente hors-ligne envoyée deux fois en même temps ne retire le
#    stock qu'une seule fois.
# --------------------------------------------------------------------------
def test_double_synchronisation_hors_ligne_retire_le_stock_une_fois(env):
    offline_id = f"off-{random.randint(10**6, 10**7)}"

    def synchroniser():
        session = env["open"]()
        try:
            return create_sale(env["payload"](2, offline_sale_id=offline_id), session)
        finally:
            session.close()

    _run_in_threads([synchroniser, synchroniser])

    check = env["open"]()
    ventes = check.query(Sale).filter(Sale.offline_sale_id == offline_id).count()
    check.close()
    stock, initial, journal = env["snapshot"]()
    assert ventes == 1, "une seule vente enregistrée"
    assert stock == INITIAL_STOCK - 2, "stock retiré une seule fois"
    assert stock == initial + journal


# --------------------------------------------------------------------------
# 4. Annulation concurrente d'une même vente : remise en stock une seule fois.
# --------------------------------------------------------------------------
def test_double_annulation_remet_le_stock_une_seule_fois(env):
    db = env["open"]()
    sale = create_sale(env["payload"](3), db)
    sale_id = sale.id
    db.close()

    def annuler():
        session = env["open"]()
        try:
            return cancel_sale(sale_id, CancelSalePayload(reason="doublon"), session)
        finally:
            session.close()

    _run_in_threads([annuler, annuler])

    stock, initial, journal = env["snapshot"]()
    assert stock == INITIAL_STOCK, "le stock revient à l'initial, une seule fois"
    assert stock == initial + journal


# --------------------------------------------------------------------------
# 5. Invariant sur une suite d'opérations : vente, annulation, corrections.
# --------------------------------------------------------------------------
def test_invariant_stock_egal_initial_plus_journal_apres_operations_mixtes(env):
    db = env["open"]()
    sale = create_sale(env["payload"](2), db)
    cancel_sale(sale.id, CancelSalePayload(reason="erreur"), db)
    create_sale(env["payload"](1), db)
    update_product(env["ctx"]["product_id"], ProductUpdate(stock=6), db=db, _allowed=None)
    db.close()

    stock, initial, journal = env["snapshot"]()
    assert stock == 6
    assert stock == initial + journal, (
        f"stock={stock}, initial={initial}, mouvements={journal}"
    )


# --------------------------------------------------------------------------
# 6. Deux ventes qui touchent les mêmes produits dans un ordre inverse
#    ([A, B] et [B, A]) ne doivent jamais se bloquer mutuellement.
#    Garde-fou de non-régression : aujourd'hui les ventes d'un même commerçant
#    sont déjà sérialisées par le verrou du commerçant (numérotation des ventes),
#    donc ce test ne démontre pas à lui seul l'effet de `lock_stock_rows`, qui
#    protège surtout les croisements achat/vente et réception/vente.
# --------------------------------------------------------------------------
def test_ventes_a_ordre_inverse_ne_se_bloquent_pas(env):
    setup = env["open"]()
    second = Product(
        merchant_id=env["ctx"]["merchant_id"], name="Fanta 33cl", unit="bouteille",
        stock=0, threshold=0, price=500, purchase_price=300, created_at=datetime.utcnow(),
    )
    setup.add(second)
    setup.flush()
    set_initial_shop_stock(second, 50, setup)
    first = setup.get(Product, env["ctx"]["product_id"])
    adjust_stock(first, 40, setup)  # 50 en stock, journalisé pour garder l'invariant
    mouvement = StockMovement(
        merchant_id=env["ctx"]["merchant_id"], product_id=first.id,
        movement_type="inventory_adjustment", quantity=40,
        reference_type="inventory_adjustment", reference_id=first.id,
    )
    setup.add(mouvement)
    setup.flush()
    record_shop_operation("stock_movement", mouvement.id, setup)
    second_id, first_id = second.id, first.id
    setup.commit()
    setup.close()

    def payload(ids):
        return SaleCreate(
            customer_id=env["ctx"]["customer_id"],
            items=[SaleItemCreate(product_id=i, quantity=1) for i in ids],
            paid_amount=1000, payment_channel="cash",
        )

    def vendre(ids):
        def job():
            session = env["open"]()
            try:
                return create_sale(payload(ids), session)
            finally:
                session.close()
        return job

    jobs = [vendre([first_id, second_id]), vendre([second_id, first_id])] * 6
    results = _run_in_threads(jobs)

    erreurs = [exc for ok, exc in results if not ok]
    assert not erreurs, f"ventes refusées ou bloquées : {erreurs[:2]}"
    check = env["open"]()
    stocks = {
        row.product_id: int(row.stock)
        for row in check.query(ShopInventory).filter_by(shop_id=env["ctx"]["shop_id"]).all()
    }
    check.close()
    assert stocks[first_id] == 50 - 12 and stocks[second_id] == 50 - 12


# --------------------------------------------------------------------------
# 7. La requête de contrôle SQL (scripts/check_stock_invariant.sql) détecte un écart.
# --------------------------------------------------------------------------
def test_requete_de_controle_detecte_un_ecart(env):
    from pathlib import Path
    from sqlalchemy import text

    sql = (Path(__file__).resolve().parents[1] / "scripts" / "check_stock_invariant.sql").read_text()
    db = env["open"]()
    sale = create_sale(env["payload"](2), db)
    cancel_sale(sale.id, CancelSalePayload(reason="test"), db)
    create_sale(env["payload"](1), db)
    update_product(env["ctx"]["product_id"], ProductUpdate(stock=7), db=db, _allowed=None)

    def lignes():
        rows = db.execute(text(sql)).mappings().all()
        return [r for r in rows if r["product_id"] == env["ctx"]["product_id"]]

    assert lignes() == [], "cohérent : aucune ligne"

    db.execute(text("UPDATE shop_inventories SET stock = stock + 5 WHERE product_id = :p"),
               {"p": env["ctx"]["product_id"]})
    db.commit()
    trouvees = lignes()
    assert len(trouvees) == 1 and trouvees[0]["ecart"] == 5
    db.close()
