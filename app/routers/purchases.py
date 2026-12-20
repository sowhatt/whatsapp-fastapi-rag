from app.services.operation_currency import operation_currency
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.product_barcode import ProductBarcode
from app.models.product import Product
from app.models.purchase import Purchase, PurchaseCancellation
from app.models.purchase_item import PurchaseItem
from app.models.supplier import Supplier
from app.models.supplier_payment import SupplierPayment
from app.models.supplier_payment_allocation import SupplierPaymentAllocation
from app.models.shop_operation import ShopOperation
from app.rbac import require_permission
from app.schemas.purchase import (
    PurchaseCreate, PurchaseRead, CancelPurchasePayload, ReceivePayload, UndeliveredPayload,
)
from app.services import purchase_reception
from app.services.shop_context_service import get_current_shop_id, get_effective_stock, record_shop_operation
from app.services.stock_ledger import apply_stock_movement, lock_stock_rows

from app.services.purchase_idempotency import reserve_purchase, save_receipt
from app.services.purchase_transactions import lock_supplier, lock_purchase, lock_products, purchase_query
from app.services.purchase_rules import (
    check_currency,
    check_due_date,
    check_purchase_date,
    check_line_total,
    reverse_weighted_average_cost,
    weighted_average_cost,
)

router = APIRouter(tags=["achats"])


def _purchases_query(db: Session):
    return purchase_query(db)


def _purchase_in_current_shop(db: Session, purchase_id: int):
    return _purchases_query(db).filter(Purchase.id == purchase_id).first()


def add_event(
    db: Session,
    entity_type: str,
    entity_id: int,
    event_type: str,
    amount_signed: int | None = None,
    note: str | None = None,
):
    from app.models.transaction_event import TransactionEvent

    db.add(
        TransactionEvent(
            entity_type=entity_type,
            entity_id=entity_id,
            event_type=event_type,
            amount_signed=amount_signed,
            note=note,
        )
    )


@router.get("/purchases/barcode/{barcode}")
def lookup_purchase_barcode(
    barcode: str,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.create")),
):
    """Scan à l'achat : retrouve le produit du commerçant à partir de son code-barres."""
    merchant_id = get_current_merchant(db)
    code = "".join(ch for ch in str(barcode or "") if ch.isdigit())
    if len(code) < 8 or len(code) > 14:
        raise HTTPException(status_code=422, detail="Code-barres invalide.")
    row = (
        db.query(Product)
        .join(ProductBarcode, (ProductBarcode.product_id == Product.id) & (ProductBarcode.barcode == code))
        .filter(ProductBarcode.merchant_id == merchant_id, Product.merchant_id == merchant_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Ce code-barres n'est associé à aucun de tes produits.")
    return {"product_id": row.id, "name": row.name, "unit": row.unit, "barcode": code}


@router.get("/purchases", response_model=list[PurchaseRead])
def list_purchases(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.read")),
):
    """Liste les achats de la boutique active, du plus récent au plus ancien."""
    purchases = _purchases_query(db).order_by(Purchase.created_at.desc(), Purchase.id.desc()).all()
    pending = purchase_reception.pending_by_purchase(db, [p.id for p in purchases])
    for purchase in purchases:
        purchase.pending_quantity = pending.get(purchase.id, 0)
    return purchases


@router.get("/purchases/to-receive")
def purchases_to_receive(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.read")),
):
    """Marchandise achetée et pas encore approvisionnée, groupée par produit."""
    return purchase_reception.to_receive(db)


@router.post("/purchases/receptions")
def receive_purchases(
    payload: ReceivePayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.create")),
):
    """Approvisionne (entrée en stock) des lignes d'achat, avec prix de vente facultatif."""
    from app.rbac import current_has_permission

    try:
        done = purchase_reception.receive_lines(
            db, payload.lines, can_set_price=current_has_permission(db, "product.update")
        )
        db.commit()
        return {"received": done}
    except Exception:
        db.rollback()
        raise


@router.post("/purchases/undelivered")
def mark_purchase_undelivered(
    payload: UndeliveredPayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.create")),
):
    """Marque une partie du reste comme non livrée par le fournisseur (aucune entrée en stock)."""
    try:
        result = purchase_reception.mark_undelivered(db, payload)
        db.commit()
    except Exception:
        db.rollback()
        raise
    try:
        from app.services import push as push_service

        item = db.query(PurchaseItem).filter(PurchaseItem.id == payload.purchase_item_id).first()
        product = db.query(Product).filter(Product.id == item.product_id).first() if item else None
        actor_id = db.info.get("pwa_user_id")
        push_service.notify_background(
            product.merchant_id if product else get_current_merchant(db),
            {
                "title": "Marchandise non livrée",
                "body": (
                    f"{push_service.actor_name(db, actor_id)} : {payload.quantity} × "
                    f"{product.name if product else 'produit'} non livré(s) — à récupérer {result['to_recover_amount']} F"
                ),
                "url": "/auth/app",
                "tag": f"undelivered-{payload.purchase_item_id}",
            },
            exclude_user_id=actor_id,
        )
    except Exception:  # noqa: BLE001
        pass
    return result


@router.post("/v2/purchases", response_model=PurchaseRead)
@router.post("/purchases", response_model=PurchaseRead)
def create_purchase(
    payload: PurchaseCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.create")),
):
    """v2 requires a durable client key; legacy route fails closed without one."""
    try:
        request_id, receipt = reserve_purchase(db, payload)
        if receipt is not None:
            db.rollback()  # release the read transaction, never refresh the immutable receipt
            return receipt
        if payload.payment_effective_at and abs(datetime.now(timezone.utc)-payload.payment_effective_at)>timedelta(minutes=5):
            raise HTTPException(422,'Le paiement initial doit être déclaré maintenant')
        # R6 : date d'achat déclarée (jamais rejouée : le reçu ci-dessus fait foi).
        check_purchase_date(db, payload.occurred_at)
        purchase = _create_purchase(payload, db)
        db.flush()
        db.refresh(purchase)
        receipt = save_receipt(db, request_id, purchase)
        db.commit()
        return receipt
    except Exception:
        db.rollback()
        raise


def _create_purchase(payload: PurchaseCreate, db: Session):
    """Crée un achat multi-produits, augmente le stock et met à jour la dette fournisseur."""
    # A named supplier is still locked first. Anonymous purchases can only be
    # fully paid; nullable supplier columns already exist in the deployed schema.
    supplier = lock_supplier(db, payload.supplier_id) if payload.supplier_id is not None else None

    if not payload.items:
        raise HTTPException(status_code=400, detail="Au moins une ligne produit est requise")

    total_amount = 0
    resolved_items = []

    products = lock_products(db, [item.product_id for item in payload.items])
    for item in payload.items:
        if item.quantity <= 0:
            raise HTTPException(status_code=400, detail="La quantité doit être supérieure à zéro")

        if item.unit_cost < 0:
            raise HTTPException(status_code=400, detail="Le coût unitaire ne peut pas être négatif")
        if item.unit_cost == 0 and not (item.line_total or 0):
            raise HTTPException(
                status_code=400,
                detail="Le prix d'achat ne peut pas être 0 : il fausserait le coût moyen du produit.",
            )

        product = products[item.product_id]
        if not product:
            raise HTTPException(status_code=404, detail=f"Produit introuvable : {item.product_id}")

        line_total = (
            item.line_total
            if item.line_total is not None
            else item.unit_cost * item.quantity
        )
        check_line_total(item.quantity, item.unit_cost, line_total)

        if line_total < 0:
            raise HTTPException(
                status_code=400,
                detail="Le montant de la ligne ne peut pas être négatif",
            )

        total_amount += line_total
        resolved_items.append((product, item.quantity, item.unit_cost, line_total))

    paid_amount = payload.paid_amount
    if paid_amount < 0:
        raise HTTPException(status_code=400, detail="Le montant payé ne peut pas être négatif")

    if paid_amount > total_amount:
        raise HTTPException(
            status_code=400,
            detail="Le montant payé ne peut pas dépasser le montant total",
        )

    remaining_amount = total_amount - paid_amount

    if remaining_amount > 0 and supplier is None:
        raise HTTPException(400, "Choisis un fournisseur pour le montant restant à payer")

    if remaining_amount > 0 and payload.due_date is None:
        raise HTTPException(
            status_code=400,
            detail="Une date d'échéance est obligatoire pour une dette fournisseur",
        )

    if remaining_amount > 0:
        check_due_date(db, payload.due_date)
    check_currency(db, payload, total_amount)

    if remaining_amount == 0:
        status = "paid"
    elif paid_amount == 0:
        status = "credit"
    else:
        status = "partial"

    # R6 : created_at (colonne naïve en UTC) = date d'achat déclarée, sinon maintenant.
    occurred_at = payload.occurred_at.astimezone(timezone.utc) if payload.occurred_at else None
    purchase_created_at = occurred_at.replace(tzinfo=None) if occurred_at else None

    purchase = Purchase(
        currency_code=operation_currency(db),
        reception_mode=payload.reception,
        supplier_id=payload.supplier_id,
        total_amount=total_amount,
        paid_amount=paid_amount,
        remaining_amount=remaining_amount,
        status=status,
        due_date=payload.due_date,
        original_amount=(
            payload.original_amount
            if payload.original_amount is not None
            else total_amount
        ),
        original_currency=(
            payload.original_currency or "XOF"
        ).upper(),
        exchange_rate=payload.exchange_rate,
        **({"created_at": purchase_created_at} if purchase_created_at else {}),
    )
    db.add(purchase)
    db.flush()
    record_shop_operation("purchase", purchase.id, db)

    supplier_payment = None
    if paid_amount > 0:
        supplier_payment = SupplierPayment(
            purchase_id=purchase.id,
            supplier_id=supplier.id if supplier else None,
            amount=paid_amount,
            channel=payload.payment_channel,
            reference=(payload.payment_reference or '').strip() or None,
            effective_at=payload.payment_effective_at or occurred_at or datetime.now(timezone.utc),
            effective_at_source='initial_declared_now' if payload.payment_effective_at else ('initial_purchase_date' if occurred_at else 'initial_server_now'),
        )
        db.add(supplier_payment)
        db.flush()

    remaining_to_allocate = paid_amount

    if payload.reception != "separate":
        # Même ordre de verrous que les ventes : pas de blocage croisé achat/vente.
        lock_stock_rows(db, [resolved[0] for resolved in resolved_items])

    for product, quantity, unit_cost, line_total in resolved_items:
        # CMUP : le coût moyen est recalculé avec le stock de la boutique
        # AVANT l'entrée (verrouillé), puis le stock est augmenté.
        separate = payload.reception == "separate"
        if not separate:
            db.flush()
            stock_before = get_effective_stock(product, db, lock=True)
            product.purchase_price = weighted_average_cost(
                stock_before, product.purchase_price, quantity, line_total,
            )
            apply_stock_movement(
                db,
                product,
                quantity,
                movement_type="purchase_in",
                reference_type="purchase",
                reference_id=purchase.id,
                note=f"Achat chez le fournisseur {supplier.name}" if supplier else "Achat comptant sans fournisseur",
                created_at=purchase_created_at,
            )

        allocated_amount = min(remaining_to_allocate, line_total)
        line_remaining = line_total - allocated_amount

        if line_remaining == 0:
            line_status = "paid"
        elif allocated_amount == 0:
            line_status = "credit"
        else:
            line_status = "partial"

        purchase_item = PurchaseItem(
            purchase_id=purchase.id,
            product_id=product.id,
            quantity=quantity,
            unit_cost=unit_cost,
            line_total=line_total,
            paid_amount=allocated_amount,
            remaining_amount=line_remaining,
            status=line_status,
            received_quantity=0 if separate else quantity,
        )
        db.add(purchase_item)
        db.flush()

        if supplier_payment is not None and allocated_amount > 0:
            db.add(
                SupplierPaymentAllocation(
                    supplier_payment_id=supplier_payment.id,
                    purchase_item_id=purchase_item.id,
                    allocated_amount=allocated_amount,
                )
            )

        remaining_to_allocate -= allocated_amount

    if supplier:
        supplier.debt += remaining_amount

    purchase.pending_quantity = (
        sum(quantity for _, quantity, _, _ in resolved_items) if payload.reception == "separate" else 0
    )

    add_event(
        db,
        "purchase",
        purchase.id,
        "created",
        amount_signed=total_amount,
        note="Achat créé",
    )

    return purchase


@router.get("/purchases/{purchase_id}/items")
def get_purchase_items(
    purchase_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.read")),
):
    """Affiche les lignes produit d’un achat de la boutique active."""
    purchase = _purchase_in_current_shop(db, purchase_id)
    if not purchase:
        raise HTTPException(status_code=404, detail="Achat introuvable")

    return db.query(PurchaseItem).filter(PurchaseItem.purchase_id == purchase_id).all()


@router.get("/purchases/{purchase_id}/payments")
def get_purchase_payments(
    purchase_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.read")),
):
    """Affiche les paiements liés à un achat de la boutique active."""
    purchase = _purchase_in_current_shop(db, purchase_id)
    if not purchase:
        raise HTTPException(status_code=404, detail="Achat introuvable")

    payments=db.query(SupplierPayment).filter(SupplierPayment.purchase_id == purchase_id).order_by(SupplierPayment.id).all()
    allocations=db.query(SupplierPaymentAllocation).filter(SupplierPaymentAllocation.supplier_payment_id.in_([p.id for p in payments])).all() if payments else []
    return [{**{c.name:getattr(p,c.name) for c in SupplierPayment.__table__.columns},
             'currency_code':purchase.currency_code,
             'allocations':[{'purchase_item_id':a.purchase_item_id,'amount':a.allocated_amount} for a in allocations if a.supplier_payment_id==p.id]} for p in payments]


@router.post("/purchases/{purchase_id}/cancel", response_model=PurchaseRead)
def cancel_purchase(
    purchase_id: int,
    payload: CancelPurchasePayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("purchase.cancel")),
):
    try:
        purchase = _cancel_purchase(purchase_id, payload, db)
        db.flush()
        db.refresh(purchase, ["cancellation"])
        receipt = PurchaseRead.model_validate(purchase)
        db.commit()
        return receipt
    except Exception:
        db.rollback()
        raise


def _cancel_purchase(purchase_id, payload, db):
    """Annule un achat sans le supprimer, corrige le stock et la dette fournisseur."""
    supplier, purchase = lock_purchase(db, purchase_id)

    if purchase.status == "cancelled":
        raise HTTPException(status_code=400, detail="Cet achat est déjà annulé")

    purchase_items = db.query(PurchaseItem).filter(PurchaseItem.purchase_id == purchase.id).all()
    if not purchase_items:
        raise HTTPException(status_code=400, detail="Cet achat ne contient aucune ligne")

    products = lock_products(db, [item.product_id for item in purchase_items])

    for item in purchase_items:
        product = products[item.product_id]
        if not product:
            continue

        # Réception séparée : on ne retire du stock que ce qui a été réellement reçu.
        received = int(item.received_quantity or 0)
        if received <= 0:
            continue
        received_value = purchase_reception._value_of(item, received)

        db.flush()
        if get_effective_stock(product, db, lock=True) < received:
            raise HTTPException(
                status_code=400,
                detail=f"Impossible d’annuler l’achat : stock insuffisant pour le produit {product.name}",
            )

        product.purchase_price = reverse_weighted_average_cost(
            get_effective_stock(product, db, lock=True),
            product.purchase_price, received, received_value,
        )
        apply_stock_movement(
            db,
            product,
            -received,
            movement_type="purchase_cancel_reversal",
            reference_type="purchase",
            reference_id=purchase.id,
            note=payload.reason,
        )

    if supplier:
        supplier.debt -= purchase.remaining_amount
        if supplier.debt < 0:
            raise HTTPException(409, "Dette fournisseur incohérente : rapprochement requis")

    # R5 : comme SaleCancellation, on trace le reste dû effacé et l'argent déjà
    # versé au fournisseur, à récupérer (avoir / remboursement fournisseur).
    db.add(PurchaseCancellation(
        purchase_id=purchase.id, merchant_id=purchase.merchant_id,
        shop_id=get_current_shop_id(db), supplier_id=purchase.supplier_id,
        actor_user_id=db.info.get('pwa_user_id'),
        payable_waived=purchase.remaining_amount, refundable_amount=purchase.paid_amount,
        reason=payload.reason,
    ))

    purchase.status = "cancelled"
    purchase.remaining_amount = 0
    purchase.cancelled_at = datetime.utcnow()
    purchase.cancellation_reason = payload.reason

    add_event(
        db,
        "purchase",
        purchase.id,
        "cancelled",
        amount_signed=-purchase.total_amount,
        note=payload.reason,
    )

    return purchase
