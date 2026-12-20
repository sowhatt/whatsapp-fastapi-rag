"""Lot F : achats et dettes fournisseurs.

R5 : annulation d'un achat payé → montant à récupérer auprès du fournisseur.
R6 : date d'achat déclarée (occurred_at) et règle des 72 h.
Dette fournisseur : pas de mise à jour perdue en concurrence (10 achats à
crédit simultanés, puis 10 règlements simultanés).

Les tests sur base réelle demandent une DATABASE_URL PostgreSQL (sautés sinon).
"""
import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.rbac import has_permission
from app.services.purchase_rules import check_purchase_date
from scripts.reconcile_supplier_debt import main as reconcile


def fake_db(role=None):
    return SimpleNamespace(info={} if role is None else {"pwa_user_id": 1, "pwa_role": role})


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


# ---------- R6 : règle de date (sans base) ----------

def test_permission_purchase_backdate_owner_manager():
    assert has_permission("OWNER", "purchase.backdate")
    assert has_permission("MANAGER", "purchase.backdate")
    for role in ("SELLER", "STOCK_MANAGER", "ACCOUNTANT"):
        assert not has_permission(role, "purchase.backdate")


def test_date_achat_fenetre_72h_sans_permission():
    check_purchase_date(fake_db("STOCK_MANAGER"), None, )
    check_purchase_date(fake_db("STOCK_MANAGER"), ago(hours=24))
    check_purchase_date(fake_db("STOCK_MANAGER"), ago(hours=71))
    with pytest.raises(HTTPException) as e:
        check_purchase_date(fake_db("STOCK_MANAGER"), ago(days=10))
    assert e.value.status_code == 403 and "72 heures" in e.value.detail


def test_date_achat_ancienne_avec_permission():
    check_purchase_date(fake_db("OWNER"), ago(days=10))
    check_purchase_date(fake_db("MANAGER"), ago(days=40))


def test_date_achat_jamais_dans_le_futur_meme_proprietaire():
    for role in ("OWNER", "MANAGER", None):
        with pytest.raises(HTTPException) as e:
            check_purchase_date(fake_db(role), ago(minutes=-10))
        assert e.value.status_code == 400
    check_purchase_date(fake_db("OWNER"), ago(minutes=-4))


def test_schema_refuse_date_future_ou_sans_fuseau():
    from pydantic import ValidationError
    from app.schemas.purchase import PurchaseCreate
    base = dict(items=[{"product_id": 1, "quantity": 1, "unit_cost": 1}])
    with pytest.raises(ValidationError):
        PurchaseCreate(**base, occurred_at=ago(hours=-1))
    with pytest.raises(ValidationError):
        PurchaseCreate(**base, occurred_at=datetime.now() - timedelta(hours=1))
    assert PurchaseCreate(**base).occurred_at is None


def test_reconcile_fournisseur_refuse_autre_base(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u@h/vraie_base")
    assert reconcile(["--database-name", "autre_base"]) == 2


# ---------- Base PostgreSQL réelle ----------

URL = os.environ.get("DATABASE_URL", "")
pg = pytest.mark.skipif(not URL.startswith("postgresql"), reason="PostgreSQL requis")


@pytest.fixture(scope="module")
def Session():
    engine = create_engine(URL, pool_size=15, max_overflow=5)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


@pytest.fixture()
def ctx(Session):
    """Commerçant, fournisseur et produit neufs ; contexte interne (toutes permissions)."""
    from app.db.tenant import set_current_merchant
    from app.models.product import Product
    from app.models.supplier import Supplier
    from app.services.merchant_service import get_or_create_merchant

    db = Session()
    merchant = get_or_create_merchant("2299" + str(uuid.uuid4().int)[:8], db)
    set_current_merchant(db, merchant.id)
    supplier = Supplier(name="Fournisseur F " + uuid.uuid4().hex[:6], debt=0)
    product = Product(name="Produit F " + uuid.uuid4().hex[:6], unit="unité", price=2000,
                      purchase_price=1000, stock=0)
    db.add_all([supplier, product])
    db.commit()
    ids = SimpleNamespace(merchant=merchant.id, supplier=supplier.id, product=product.id)
    db.close()
    return ids


def session_for(Session, ctx):
    from app.db.tenant import set_current_merchant
    db = Session()
    set_current_merchant(db, ctx.merchant)
    return db


def purchase(Session, ctx, paid=0, qty=1, cost=1000, **extra):
    from app.routers.purchases import create_purchase
    from app.schemas.purchase import PurchaseCreate
    db = session_for(Session, ctx)
    try:
        payload = PurchaseCreate(
            idempotency_key="lotf-" + uuid.uuid4().hex, supplier_id=ctx.supplier,
            items=[{"product_id": ctx.product, "quantity": qty, "unit_cost": cost}],
            paid_amount=paid, due_date=(datetime.now(timezone.utc) + timedelta(days=7)).date(),
            **extra)
        return create_purchase(payload, db)
    finally:
        db.close()


def supplier_debt(Session, ctx):
    db = Session()
    try:
        return db.execute(text("select debt from suppliers where id=:i"), {"i": ctx.supplier}).scalar_one()
    finally:
        db.close()


@pg
def test_r5_annulation_achat_partiellement_paye_trace_le_montant_a_recuperer(Session, ctx):
    from app.routers.purchases import cancel_purchase, list_purchases
    from app.schemas.purchase import CancelPurchasePayload
    receipt = purchase(Session, ctx, paid=3000, qty=10, cost=1000)
    assert receipt.refundable_amount == 0 and supplier_debt(Session, ctx) == 7000
    db = session_for(Session, ctx)
    cancelled = cancel_purchase(receipt.id, CancelPurchasePayload(reason="Marchandise refusée"), db)
    db.close()
    assert cancelled.status == "cancelled"
    assert cancelled.refundable_amount == 3000
    assert supplier_debt(Session, ctx) == 0
    db = session_for(Session, ctx)
    row = db.execute(text("select payable_waived, refundable_amount, supplier_id, reason "
                          "from purchase_cancellations where purchase_id=:i"), {"i": receipt.id}).one()
    assert tuple(row) == (7000, 3000, ctx.supplier, "Marchandise refusée")
    listed = {p.id: p for p in list_purchases(db)}
    assert listed[receipt.id].refundable_amount == 3000
    db.close()


@pg
def test_r6_achat_date_de_la_veille(Session, ctx):
    when = ago(days=1)
    receipt = purchase(Session, ctx, paid=1000, qty=1, cost=1000, occurred_at=when)
    created = receipt.created_at.replace(tzinfo=timezone.utc) if receipt.created_at.tzinfo is None else receipt.created_at
    assert abs(created - when) < timedelta(seconds=1)
    db = Session()
    moved = db.execute(text("select created_at from stock_movements where reference_type='purchase' "
                            "and reference_id=:i"), {"i": receipt.id}).scalar_one()
    paid_at, source = db.execute(text("select effective_at, effective_at_source from supplier_payments "
                                      "where purchase_id=:i"), {"i": receipt.id}).one()
    db.close()
    assert abs(moved.replace(tzinfo=timezone.utc) - when) < timedelta(seconds=1)
    assert abs(paid_at - when) < timedelta(seconds=1) and source == "initial_purchase_date"


@pg
def test_r6_empreinte_idempotence_inchangee_sans_date(Session, ctx):
    """Un achat rejoué sans occurred_at garde l'empreinte d'avant le lot F."""
    from app.schemas.purchase import PurchaseCreate
    key = "lotf-" + uuid.uuid4().hex
    body = dict(idempotency_key=key, supplier_id=ctx.supplier,
                items=[{"product_id": ctx.product, "quantity": 1, "unit_cost": 500}],
                paid_amount=500, payment_channel="cash")
    from app.routers.purchases import create_purchase
    db = session_for(Session, ctx)
    first = create_purchase(PurchaseCreate(**body), db)
    db.close()
    # Empreinte calculée comme avant l'ajout du champ (clé absente du payload).
    legacy = PurchaseCreate(**body).model_dump(mode="json", exclude={"idempotency_key"})
    for k in ("payment_effective_at", "payment_reference", "occurred_at", "reception"):
        legacy.pop(k, None)
    expected = hashlib.sha256(json.dumps(legacy, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode()).hexdigest()
    db = Session()
    stored = db.execute(text("select payload_hash from purchase_requests where request_key=:k"),
                        {"k": key}).scalar_one()
    db.close()
    assert stored == expected
    db = session_for(Session, ctx)
    again = create_purchase(PurchaseCreate(**body, occurred_at=None), db)
    db.close()
    assert again.id == first.id


def run_parallel(fn, n=10):
    barrier = threading.Barrier(n)
    errors = []

    def worker(i):
        try:
            barrier.wait()
            fn(i)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


@pg
def test_dette_fournisseur_concurrence_achats_puis_reglements(Session, ctx):
    receipts = {}

    def buy(i):
        receipts[i] = purchase(Session, ctx, paid=0, qty=1, cost=1000 + i)

    assert run_parallel(buy) == []
    expected = sum(1000 + i for i in range(10))
    assert supplier_debt(Session, ctx) == expected

    from app.routers.supplier_payments import create_supplier_payment
    from app.schemas.supplier_payment import SupplierPaymentCreate

    def pay(i):
        db = session_for(Session, ctx)
        try:
            create_supplier_payment(SupplierPaymentCreate(
                idempotency_key="lotf-pay-" + uuid.uuid4().hex, purchase_id=receipts[i].id,
                supplier_id=ctx.supplier, amount=500, channel="cash"), db)
        finally:
            db.close()

    assert run_parallel(pay) == []
    assert supplier_debt(Session, ctx) == expected - 10 * 500

    # Le rapprochement ne voit aucun écart pour ce fournisseur.
    db = Session()
    gap = db.execute(text("""select s.debt - coalesce(sum(p.remaining_amount),0) from suppliers s
        left join purchases p on p.supplier_id=s.id and p.status<>'cancelled'
        where s.id=:i group by s.debt"""), {"i": ctx.supplier}).scalar_one()
    db.close()
    assert gap == 0


@pg
def test_reconcile_fournisseur_constat_sans_ecriture(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", URL)
    assert reconcile(["--database-name", make_url(URL).database]) == 0
    assert "fournisseur(s) examiné(s)" in capsys.readouterr().out
