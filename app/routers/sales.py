from app.services.operation_currency import operation_currency
from datetime import datetime
from datetime import timezone
from app.services.payment_transactions import lock_payment_target
from app.models.customer_refund import SaleCancellation
import hashlib
import json
import time

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.auth import _effective_shop_role, require_pwa_merchant
from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.payment import Payment
from app.models.payment_allocation import PaymentAllocation
from app.models.product import Product
from app.models.product_barcode import ProductBarcode
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.rbac import (
    current_has_permission, has_permission, is_owner_or_internal, require_permission,
)
from app.services.payment_dates import check_declared_moment
from app.schemas.cancel_sale import CancelSalePayload
from app.schemas.sale import (
    OfflineSaleSyncCreate,
    SaleCreate,
    SaleRead,
)
from app.services.shop_context_service import (
    get_current_shop_id,
    get_effective_stock,
    record_shop_operation,
)
from app.services.stock_ledger import apply_stock_movement, lock_stock_rows


def _sale_business_date(db: Session, occurred_at):
    """Jour de la vente dans le fuseau de la boutique (UTC si le fuseau n'est pas configuré)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    from app.models.shop import Shop
    moment = occurred_at or datetime.now(timezone.utc)
    shop_id = get_current_shop_id(db)
    name = db.query(Shop.business_timezone).filter(Shop.id == shop_id).scalar() if shop_id else None
    try:
        tz = ZoneInfo(name) if name else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
    return moment.astimezone(tz).date()


def _offline_sale_payload_hash(payload: SaleCreate) -> str:
    """
    Empreinte déterministe du contenu métier d'une vente offline.

    L'ordre des lignes ne doit pas modifier l'empreinte :
    les items sont triés avant sérialisation.
    """

    items = [
        {
            "product_id": int(item.product_id),
            "quantity": int(item.quantity),
            "unit_price": item.unit_price,
            "line_total": item.line_total,
        }
        for item in payload.items
    ]

    items.sort(
        key=lambda item: (
            item["product_id"],
            item["quantity"],
            item["unit_price"]
            if item["unit_price"] is not None
            else -1,
            item["line_total"]
            if item["line_total"] is not None
            else -1,
        )
    )

    canonical = {
        "customer_id": payload.customer_id,
        "items": items,
        "paid_amount": payload.paid_amount,
        "payment_channel": payload.payment_channel,
        "due_date": (
            payload.due_date.isoformat()
            if payload.due_date is not None
            else None
        ),
    }

    if payload.occurred_at is not None:
        canonical['occurred_at'] = payload.occurred_at.isoformat()
    encoded = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


router = APIRouter(tags=["ventes"])


def _sales_query(db: Session):
    """Scope sales to the active shop when a shop context is selected."""
    query = db.query(Sale)
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        return query
    return query.join(
        ShopOperation,
        (ShopOperation.entity_type == "sale")
        & (ShopOperation.entity_id == Sale.id),
    ).filter(ShopOperation.shop_id == shop_id)


def _sale_in_current_shop(db: Session, sale_id: int):
    return _sales_query(db).filter(Sale.id == sale_id).first()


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


def allocate_sale_number(
    db: Session,
    merchant_id: int | None,
) -> int | None:
    if merchant_id is None:
        return None

    (
        db.query(Merchant.id)
        .filter(Merchant.id == merchant_id)
        .with_for_update()
        .one()
    )

    current_max = (
        db.query(func.max(Sale.sale_number))
        .filter(Sale.merchant_id == merchant_id)
        .scalar()
    )

    return int(current_max or 0) + 1


@router.get("/sales", response_model=list[SaleRead])
def list_sales(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.read")),
):
    return (
        _sales_query(db)
        .order_by(Sale.created_at.desc(), Sale.id.desc())
        .all()
    )



@router.get("/sales/frequent-products")
def frequent_sale_products(
    limit: int = 8,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.read")),
):
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(status_code=409, detail="Sélectionne d'abord une boutique.")

    safe_limit = max(1, min(int(limit or 8), 20))

    rows = (
        db.query(
            SaleItem.product_id.label("product_id"),
            func.sum(SaleItem.quantity).label("quantity_sold"),
            func.count(SaleItem.id).label("line_count"),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(
            ShopOperation,
            (ShopOperation.entity_type == "sale")
            & (ShopOperation.entity_id == Sale.id),
        )
        .filter(
            ShopOperation.shop_id == shop_id,
            Sale.status != "cancelled",
        )
        .group_by(SaleItem.product_id)
        .order_by(
            func.sum(SaleItem.quantity).desc(),
            func.count(SaleItem.id).desc(),
            SaleItem.product_id.asc(),
        )
        .limit(safe_limit)
        .all()
    )

    return [
        {
            "product_id": int(row.product_id),
            "quantity_sold": int(row.quantity_sold or 0),
            "line_count": int(row.line_count or 0),
        }
        for row in rows
    ]


@router.get("/sales/barcode/{barcode}")
def lookup_sale_barcode(
    barcode: str,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.create")),
):
    shop_id = get_current_shop_id(db)
    merchant_id = get_current_merchant(db)
    if shop_id is None:
        raise HTTPException(status_code=409, detail="Sélectionne d'abord une boutique.")

    code = "".join(ch for ch in str(barcode or "") if ch.isdigit())
    if len(code) < 8 or len(code) > 14:
        raise HTTPException(status_code=422, detail="Code-barres invalide.")

    row = (
        db.query(Product, ShopInventory)
        .join(
            ProductBarcode,
            (ProductBarcode.product_id == Product.id)
            & (ProductBarcode.barcode == code),
        )
        .join(
            ShopInventory,
            (ShopInventory.product_id == Product.id)
            & (ShopInventory.shop_id == shop_id),
        )
        .filter(
            ProductBarcode.merchant_id == merchant_id,
            Product.merchant_id == merchant_id,
            ShopInventory.merchant_id == merchant_id,
        )
        .first()
    )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Ce code-barres n'est pas associé à un produit de la boutique active.",
        )

    product, inventory = row
    return {
        "product_id": product.id,
        "name": product.name,
        "price": product.price,
        "stock": int(inventory.stock or 0),
        "unit": product.unit,
        "barcode": code,
    }


@router.post("/sales", response_model=SaleRead)
def create_sale(
    payload: SaleCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.create")),
):
    _sale_audit_started = time.monotonic()

    merchant_id = get_current_merchant(db)

    from app.services.bar_service import ensure_direct_sale_allowed
    ensure_direct_sale_allowed(db)

    from app.services.cash_register import ensure_cash_open_for_sale
    ensure_cash_open_for_sale(db, get_current_shop_id(db))

    _sale_audit: dict[str, float | int | None] = {
        "merchant_id": merchant_id,
        "item_count": len(payload.items),
    }

    # --------------------------------------------------
    # P3 OFFLINE — replay safe
    # --------------------------------------------------
    #
    # Un même offline_sale_id peut être présenté plusieurs fois
    # après une coupure réseau. Si la vente existe déjà pour ce
    # commerçant, on retourne la vente existante sans recréer :
    # - la vente,
    # - le paiement,
    # - les SaleItem,
    # - les mouvements de stock.
    #
    offline_payload_hash = None

    if payload.offline_sale_id:
        offline_payload_hash = _offline_sale_payload_hash(
            payload
        )

        existing_offline_sale = (
            db.query(Sale)
            .filter(
                Sale.merchant_id == merchant_id,
                Sale.offline_sale_id == payload.offline_sale_id,
            )
            .first()
        )

        if existing_offline_sale is not None:
            if (
                existing_offline_sale.offline_payload_hash
                != offline_payload_hash
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Conflit d'idempotence : cette vente "
                        "offline existe déjà avec un contenu différent"
                    ),
                )

            return existing_offline_sale

    # M3 : contrôle de la date déclarée APRÈS le rejeu idempotent, pour
    # qu'une vente offline déjà enregistrée reste rejouable même après 72 h.
    check_declared_moment(db, payload.occurred_at, "La date de la vente")

    _stage_started = time.monotonic()
    cached_customer = db.info.get("_whatzabi_resolved_sale_customer")
    customer = None
    customer_source = "none"

    if payload.customer_id is not None:
        if cached_customer is not None and cached_customer.id == payload.customer_id:
            customer = cached_customer
            customer_source = "request_cache"
        else:
            customer = (
                db.query(Customer)
                .filter(Customer.id == payload.customer_id)
                .first()
            )
            customer_source = "database"

        if not customer:
            raise HTTPException(status_code=404, detail="Client introuvable")

    _sale_audit["customer_source"] = customer_source
    _sale_audit["customer_lookup_s"] = round(time.monotonic() - _stage_started, 3)

    if not payload.items:
        raise HTTPException(status_code=400, detail="Au moins une ligne produit est requise")

    total_amount = 0
    resolved_items = []
    consumed_price_requests = []
    _stage_started = time.monotonic()

    for item in payload.items:
        if item.quantity <= 0:
            raise HTTPException(status_code=400, detail="La quantité doit être supérieure à zéro")

        cached_products = db.info.get("_whatzabi_resolved_sale_products", {})
        product = cached_products.get(item.product_id)

        if product is None:
            product = db.query(Product).filter(Product.id == item.product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail=f"Produit introuvable : {item.product_id}")

        available_stock = get_effective_stock(product, db)
        if available_stock < item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Stock insuffisant pour le produit {product.name}",
            )

        unit_price = item.unit_price if item.unit_price is not None else product.price
        if unit_price <= 0:
            raise HTTPException(
                status_code=400,
                detail="Le prix unitaire doit être supérieur à zéro",
            )
        catalog_price = int(product.price or 0)
        approved_request = None
        # Note de table : le prix annoncé à la commande est honoré, même si le catalogue a changé.
        ordered_price = (product.id, unit_price) in db.info.get("tab_prices", frozenset())
        if unit_price != catalog_price and not ordered_price:
            if not current_has_permission(db, "sale.price_override"):
                if item.price_request_id is None:
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            f"Prix modifié pour {product.name} : seul un propriétaire "
                            "ou un gérant peut vendre à un autre prix que le prix "
                            f"catalogue ({catalog_price} F). Fais une demande de prix."
                        ),
                    )
                from app.services.price_requests import consume_for_sale
                approved_request = consume_for_sale(
                    db, item.price_request_id, db.info.get("pwa_user_id"),
                    product.id, product.name, item.quantity, unit_price,
                )
                consumed_price_requests.append(approved_request)
            purchase_price = int(product.purchase_price or 0)
            if (
                unit_price < purchase_price
                and approved_request is None
                and not is_owner_or_internal(db)
            ):
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Prix de {product.name} inférieur au coût d'achat "
                        f"({purchase_price} F) : seul le propriétaire peut vendre à perte"
                    ),
                )

        line_total = unit_price * item.quantity
        if item.line_total is not None and item.line_total != line_total:
            raise HTTPException(
                status_code=400,
                detail="Le total de ligne doit correspondre au prix unitaire multiplié par la quantité",
            )
        total_amount += line_total
        price_reason = (item.price_reason or "").strip() or None
        if approved_request is not None:
            price_reason = approved_request.reason
        resolved_items.append(
            (
                product,
                item.quantity,
                unit_price,
                line_total,
                int(product.purchase_price or 0),
                catalog_price,
                price_reason if unit_price != catalog_price else None,
                approved_request.decided_by_user_id if approved_request is not None else None,
            )
        )

    _sale_audit["product_resolution_s"] = round(time.monotonic() - _stage_started, 3)

    paid_amount = payload.paid_amount
    if paid_amount < 0:
        raise HTTPException(status_code=400, detail="Le montant payé ne peut pas être négatif")
    if paid_amount > total_amount:
        raise HTTPException(status_code=400, detail="Le montant payé ne peut pas dépasser le montant total")
    if payload.payment_splits and sum(s.amount for s in payload.payment_splits) != paid_amount:
        raise HTTPException(status_code=400, detail="La somme des paiements doit égaler le montant payé")

    remaining_amount = total_amount - paid_amount

    if remaining_amount > 0 and customer is None:
        raise HTTPException(
            status_code=400,
            detail="Un client est obligatoire pour une vente à crédit ou partiellement payée",
        )

    if remaining_amount > 0 and payload.due_date is None:
        raise HTTPException(
            status_code=400,
            detail="Une date d'échéance est obligatoire pour une créance client",
        )

    if remaining_amount > 0 and payload.due_date < _sale_business_date(db, payload.occurred_at):
        raise HTTPException(
            status_code=400,
            detail="L'échéance ne peut pas être antérieure à la date de la vente",
        )

    if remaining_amount == 0:
        status = "paid"
    elif paid_amount == 0:
        status = "credit"
    else:
        status = "partial"

    if merchant_id is None:
        merchant_id = getattr(customer, "merchant_id", None)

    _stage_started = time.monotonic()
    sale_number = allocate_sale_number(db, merchant_id)
    _sale_audit["number_allocation_s"] = round(time.monotonic() - _stage_started, 3)

    sale = Sale(
        currency_code=operation_currency(db),        merchant_id=merchant_id,
        sale_number=sale_number,
        offline_sale_id=payload.offline_sale_id,
        offline_payload_hash=offline_payload_hash,
        customer_id=payload.customer_id,
        total_amount=total_amount,
        paid_amount=paid_amount,
        remaining_amount=remaining_amount,
        status=status,
        due_date=payload.due_date,
    )
    if payload.occurred_at is not None:
        sale.created_at = payload.occurred_at.astimezone(timezone.utc).replace(tzinfo=None)
    _stage_started = time.monotonic()
    db.add(sale)

    try:
        db.flush()
    except IntegrityError:
        # Deux synchronisations concurrentes peuvent présenter
        # exactement le même offline_sale_id.
        #
        # La contrainte UNIQUE protège la base ; après rollback,
        # on retourne simplement la vente créée par l'autre requête.
        if not payload.offline_sale_id:
            raise

        db.rollback()

        existing_offline_sale = (
            db.query(Sale)
            .filter(
                Sale.merchant_id == merchant_id,
                Sale.offline_sale_id == payload.offline_sale_id,
            )
            .first()
        )

        if existing_offline_sale is None:
            raise

        if (
            existing_offline_sale.offline_payload_hash
            != offline_payload_hash
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Conflit d'idempotence : cette vente "
                    "offline existe déjà avec un contenu différent"
                ),
            )

        return existing_offline_sale

    record_shop_operation("sale", sale.id, db)
    _sale_audit["sale_flush_s"] = round(time.monotonic() - _stage_started, 3)

    for approved in consumed_price_requests:
        approved.status = "used"
        approved.used_sale_id = sale.id

    remaining_to_allocate = paid_amount
    created_sale_items: list[SaleItem] = []
    _stage_started = time.monotonic()

    price_author_id = db.info.get("pwa_user_id")
    # Verrous de stock dans un ordre fixe : deux ventes [A, B] et [B, A] ne se bloquent pas.
    lock_stock_rows(db, [resolved[0] for resolved in resolved_items])
    for (
        product,
        quantity,
        unit_price,
        line_total,
        unit_cost_snapshot,
        catalog_price_snapshot,
        price_reason,
        price_approver_id,
    ) in resolved_items:
        try:
            apply_stock_movement(
                db,
                product,
                -quantity,
                movement_type="sale_out",
                reference_type="sale",
                reference_id=sale.id,
                note=(
                    f"Vente au client {customer.name}"
                    if customer is not None
                    else "Vente comptoir"
                ),
                # Heure de la vente (vente hors ligne : celle déclarée), pas de son insertion.
                occurred_at=sale.created_at,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Stock insuffisant pour le produit {product.name}") from exc

        allocated_amount = min(remaining_to_allocate, line_total)
        line_remaining = line_total - allocated_amount

        if line_remaining == 0:
            line_status = "paid"
        elif allocated_amount == 0:
            line_status = "credit"
        else:
            line_status = "partial"

        sale_item = SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            quantity=quantity,
            unit_price=unit_price,
            unit_cost_snapshot=unit_cost_snapshot,
            catalog_price_snapshot=catalog_price_snapshot,
            price_changed_by_user_id=(
                price_author_id if unit_price != catalog_price_snapshot else None
            ),
            price_change_reason=price_reason,
            price_approved_by_user_id=price_approver_id,
            line_total=line_total,
            paid_amount=allocated_amount,
            remaining_amount=line_remaining,
            status=line_status,
        )
        db.add(sale_item)
        db.flush()
        created_sale_items.append(sale_item)
        remaining_to_allocate -= allocated_amount

    _sale_audit["items_stage_s"] = round(time.monotonic() - _stage_started, 3)
    _stage_started = time.monotonic()

    if paid_amount > 0:
        effective_at = payload.occurred_at or (None if db.info.get('offline_sync') else datetime.now(timezone.utc))
        if payload.payment_splits:
            parts = [(s.channel, s.amount, (s.reference or '').strip() or None) for s in payload.payment_splits]
        else:
            parts = [(payload.payment_channel, paid_amount, (payload.payment_reference or '').strip() or None)]
        capacity = {si.id: si.paid_amount for si in created_sale_items if si.paid_amount > 0}
        for channel, part_amount, part_reference in parts:
            payment = Payment(
                sale_id=sale.id,
                customer_id=customer.id if customer is not None else None,
                amount=part_amount,
                channel=channel,
                reference=part_reference,
                effective_at=effective_at,
            )
            db.add(payment)
            db.flush()
            left = part_amount
            for sale_item in created_sale_items:
                take = min(left, capacity.get(sale_item.id, 0))
                if take > 0:
                    db.add(PaymentAllocation(payment_id=payment.id, sale_item_id=sale_item.id, allocated_amount=take))
                    capacity[sale_item.id] -= take
                    left -= take
                if left == 0:
                    break

    _sale_audit["payment_stage_s"] = round(time.monotonic() - _stage_started, 3)
    if customer is not None and remaining_amount:
        # C1 : incrément atomique côté SQL (UPDATE ... SET debt = debt + :x)
        # pour ne perdre aucune mise à jour entre ventes concurrentes.
        customer.debt = Customer.debt + remaining_amount

    add_event(
        db,
        "sale",
        sale.id,
        "created",
        amount_signed=total_amount,
        note="Vente créée",
    )

    _stage_started = time.monotonic()
    previous_expire_on_commit = db.expire_on_commit
    db.expire_on_commit = False
    try:
        db.commit()
    finally:
        db.expire_on_commit = previous_expire_on_commit

    try:
        # Rupture provoquée par cette vente : prévient le patron, hors requête.
        from app.services import push as push_service

        emptied = sorted({p.name for p, *_rest in resolved_items if int(get_effective_stock(p, db) or 0) <= 0})
        if emptied:
            push_service.notify_background(sale.merchant_id, push_service.stockout_payload(emptied))
    except Exception:  # noqa: BLE001 - le push ne doit jamais faire échouer une vente
        pass

    _sale_audit["commit_s"] = round(time.monotonic() - _stage_started, 3)
    _sale_audit["refresh_s"] = 0.0
    _sale_audit["sale_id"] = sale.id
    _sale_audit["sale_number"] = sale.reference_number
    _sale_audit["total_s"] = round(time.monotonic() - _sale_audit_started, 3)

    print("SALE WRITE AUDIT:", _sale_audit)
    return sale


@router.post(
    "/sales/offline-sync",
    response_model=SaleRead,
)
def sync_offline_sale(
    payload: OfflineSaleSyncCreate,
    merchant: Merchant = Depends(require_pwa_merchant),
    db: Session = Depends(get_db),
):
    """
    Synchronise une vente créée hors ligne dans sa boutique d'origine.

    La boutique portée dans le JWT courant peut avoir changé depuis
    la création offline. On revalide donc explicitement la boutique
    historique et le rôle de l'utilisateur sur cette boutique.
    """

    user_id = db.info.get("pwa_user_id")

    if user_id is None:
        raise HTTPException(
            status_code=403,
            detail="Compte utilisateur requis pour synchroniser une vente offline",
        )

    user = (
        db.query(MerchantUser)
        .filter(
            MerchantUser.id == int(user_id),
            MerchantUser.merchant_id == merchant.id,
            MerchantUser.is_active.is_(True),
        )
        .first()
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Utilisateur inactif ou introuvable",
        )

    # Réutilise exactement la même règle de sécurité que select-shop.
    target_role = _effective_shop_role(
        db,
        merchant_id=merchant.id,
        user=user,
        shop_id=payload.shop_id,
    )

    if not has_permission(
        target_role,
        "sale.create",
    ):
        raise HTTPException(
            status_code=403,
            detail="Permission requise : sale.create",
        )

    # Sauvegarder le contexte JWT courant.
    previous_shop_id = db.info.get("pwa_shop_id")
    previous_role = db.info.get("pwa_role")

    try:
        # La vente doit être imputée à la boutique dans laquelle
        # elle a réellement été créée, et non à la boutique
        # actuellement ouverte lors du retour du réseau.
        db.info["pwa_shop_id"] = payload.shop_id
        db.info["pwa_role"] = target_role
        db.info["offline_sync"] = True

        return create_sale(
            payload.sale,
            db,
            None,
        )

    finally:
        db.info.pop("offline_sync", None)
        if previous_shop_id is None:
            db.info.pop("pwa_shop_id", None)
        else:
            db.info["pwa_shop_id"] = previous_shop_id

        if previous_role is None:
            db.info.pop("pwa_role", None)
        else:
            db.info["pwa_role"] = previous_role


@router.get("/sales/{sale_id}/items")
def get_sale_items(
    sale_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.read")),
):
    sale = _sale_in_current_shop(db, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Vente introuvable")
    return db.query(SaleItem).filter(SaleItem.sale_id == sale_id).all()


@router.get("/sales/{sale_id}/payments")
def get_sale_payments(
    sale_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.read")),
):
    sale = _sale_in_current_shop(db, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Vente introuvable")
    return db.query(Payment).filter(Payment.sale_id == sale_id).all()


@router.post("/sales/{sale_id}/cancel", response_model=SaleRead)
def cancel_sale(
    sale_id: int,
    payload: CancelSalePayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.cancel")),
):
    customer, sale, locked_items = lock_payment_target(db, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Vente introuvable")
    if sale.status == "cancelled":
        raise HTTPException(status_code=400, detail="Cette vente est déjà annulée")

    sale_items = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all()
    if not sale_items:
        raise HTTPException(status_code=400, detail="Cette vente ne contient aucune ligne")

    customer = None
    if sale.customer_id:
        customer = db.query(Customer).filter(Customer.id == sale.customer_id).first()

    from app.models.sale_photo_import import SalePhotoImport
    imported = db.query(SalePhotoImport).filter(SalePhotoImport.sale_id == sale.id).first()
    stock_applied = imported is None or imported.stock_applied

    products_by_id = {}
    for item in sale_items:
        found_product = db.query(Product).filter(Product.id == item.product_id).first()
        if found_product:
            products_by_id[item.product_id] = found_product
    if stock_applied:
        lock_stock_rows(db, products_by_id.values())

    for item in sale_items:
        product = products_by_id.get(item.product_id)
        if product and stock_applied:
            apply_stock_movement(
                db,
                product,
                item.quantity,
                movement_type="sale_cancel_reversal",
                reference_type="sale",
                reference_id=sale.id,
                note=payload.reason,
            )

    if customer:
        customer.debt = max(0, customer.debt - sale.remaining_amount)

    db.add(SaleCancellation(sale_id=sale.id, merchant_id=sale.merchant_id,
        shop_id=get_current_shop_id(db), actor_user_id=db.info.get('pwa_user_id'),
        receivable_waived=sale.remaining_amount, refundable_amount=sale.paid_amount,
        reason=payload.reason))
    sale.status = "cancelled"
    sale.remaining_amount = 0

    add_event(
        db,
        "sale",
        sale.id,
        "cancelled",
        amount_signed=-sale.total_amount,
        note=payload.reason,
    )

    db.commit()
    db.refresh(sale)
    return sale


@router.post("/sales/{sale_id}/reminder")
def prepare_sale_reminder(
    sale_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("payment.create")),
):
    """Prépare la relance WhatsApp d'une créance et note la relance.

    Le message n'est pas envoyé par le serveur : la PWA ouvre WhatsApp
    (lien wa.me) et le commerçant envoie lui-même.
    """
    from app.models.shop import Shop
    from app.services.debt_reminder import reminder_message, whatsapp_number, whatsapp_url

    sale = _sale_in_current_shop(db, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Vente introuvable")
    if sale.status == "cancelled" or int(sale.remaining_amount or 0) <= 0:
        raise HTTPException(status_code=400, detail="Cette vente n'a plus de reste à payer")
    customer = (
        db.query(Customer).filter(Customer.id == sale.customer_id).first()
        if sale.customer_id else None
    )
    if not customer:
        raise HTTPException(status_code=400, detail="Aucun client lié à cette vente")

    merchant_id = get_current_merchant(db)
    merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first() if merchant_id else None
    shop_id = get_current_shop_id(db)
    shop_name = db.query(Shop.name).filter(Shop.id == shop_id).scalar() if shop_id else None
    shop_name = shop_name or getattr(merchant, "shop_name", None)
    country = getattr(merchant, "country_code", None) or "BJ"

    number = whatsapp_number(customer.phone, country)
    message = reminder_message(
        customer_name=customer.name,
        shop_name=shop_name,
        sale_date=sale.created_at.date() if sale.created_at else None,
        remaining=int(sale.remaining_amount or 0),
        currency=sale.currency_code,
        due_date=sale.due_date,
        today=_sale_business_date(db, None),
    )
    previous = sale.last_reminder_at
    sale.last_reminder_at = datetime.utcnow()
    sale.reminder_count = int(sale.reminder_count or 0) + 1
    add_event(db, "sale", sale.id, "reminder_prepared", note=f"Relance WhatsApp n°{sale.reminder_count}")
    db.commit()
    return {
        "sale_id": sale.id,
        "customer_name": customer.name,
        "phone": number,
        "message": message,
        "whatsapp_url": whatsapp_url(number, message),
        "reminder_count": sale.reminder_count,
        "last_reminder_at": sale.last_reminder_at.isoformat(),
        "previous_reminder_at": previous.isoformat() if previous else None,
    }
