"""Vente du Shop créée à la remise d'une commande Online.

Sans cette vente, une commande Online fait baisser le stock mais n'apparaît ni dans le
chiffre d'affaires, ni dans la marge, ni dans les créances, ni dans « vendu sur 30 jours ».

Règles :
- Appelé dans la transaction de `update_order_status` (passage à « completed ») et dans celle
  de `update_payment_status` (paiement reçu après la remise). Jamais en dehors.
- Idempotent : une seule vente par commande, retrouvée grâce à un `offline_sale_id`
  déterministe (contrainte unique du Shop) ; aucune colonne ni table ajoutée.
- Le stock est déjà sorti par `settle_order_stock` (mouvement `online_sale_out`) : la vente
  n'ajoute AUCUN mouvement de stock, pour ne jamais déduire deux fois.
- Montant de la vente = total des lignes de produits. Les frais de livraison n'y entrent pas :
  ce sont des frais, pas une vente de marchandise (marge et coût restent exacts).
- Commande payée : vente « paid » avec son paiement. Non payée : créance (« credit »), à
  encaisser plus tard ; le paiement est ajouté quand la commande passe à « paid ».
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.domains.online.internal.order_models import OnlineOrder, OnlineOrderItem
from app.domains.online.internal.stock_policy import resolve_stock_policy
from app.models.customer import Customer  # noqa: F401  (FK de Sale/Payment.customer_id)
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser  # noqa: F401  (FK de ShopOperation.user_id)
from app.models.payment import Payment
from app.models.payment_allocation import PaymentAllocation
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.shop_operation import ShopOperation
from app.models.transaction_event import TransactionEvent

_NAMESPACE = uuid.UUID("6f1d3c52-6b7e-4f0a-9d0e-5a1c2b3d4e5f")
_CHANNELS = {"cash_on_delivery": "cash", "cash": "cash", "mobile_money": "mobile_money"}


def sale_key(order_id: int) -> str:
    """Identifiant stable (36 caractères) de la vente d'une commande."""
    return str(uuid.uuid5(_NAMESPACE, f"online-order:{order_id}"))


def _find_sale(order: OnlineOrder, db: Session) -> Sale | None:
    return (
        db.query(Sale)
        .filter(Sale.merchant_id == order.merchant_id,
                Sale.offline_sale_id == sale_key(order.id))
        .first()
    )


def _next_sale_number(merchant_id: int, db: Session) -> int:
    # Même règle que le Shop : verrou sur le commerçant puis max + 1.
    db.query(Merchant.id).filter(Merchant.id == merchant_id).with_for_update().one()
    current = db.query(func.max(Sale.sale_number)).filter(Sale.merchant_id == merchant_id).scalar()
    return int(current or 0) + 1


def _fulfilment_shop_id(order: OnlineOrder, db: Session) -> int | None:
    """Boutique de préparation du commerçant, quel que soit le mode de stock des produits.

    On la demande sans produit : la politique d'un article « sur commande » ou « quantité du
    jour » ne désigne aucune boutique, et la vente disparaissait alors des chiffres du Shop.
    None si le choix est impossible (aucune boutique, ou plusieurs sans boutique désignée).
    """
    return resolve_stock_policy(merchant_id=order.merchant_id, product_id=None, db=db).shop_id


def _add_payment(order: OnlineOrder, sale: Sale, db: Session) -> None:
    """Encaisse le solde de la vente (une seule fois) quand la commande est payée."""
    if order.payment_status != "paid" or sale.remaining_amount <= 0:
        return
    amount = int(sale.remaining_amount)
    payment = Payment(
        merchant_id=order.merchant_id, sale_id=sale.id, customer_id=None, amount=amount,
        channel=_CHANNELS.get(order.payment_method, "cash"), reference=order.reference,
    )
    db.add(payment)
    db.flush()
    items = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all()
    for item in items:
        due = int(item.remaining_amount or 0)
        if due <= 0:
            continue
        db.add(PaymentAllocation(
            payment_id=payment.id, sale_item_id=item.id, allocated_amount=due,
        ))
        item.paid_amount = int(item.paid_amount or 0) + due
        item.remaining_amount = 0
        item.status = "paid"
    sale.paid_amount = int(sale.paid_amount or 0) + amount
    sale.remaining_amount = 0
    sale.status = "paid"
    sale.due_date = None
    db.add(TransactionEvent(
        merchant_id=order.merchant_id, entity_type="sale", entity_id=sale.id,
        event_type="payment", amount_signed=amount,
        note=f"Paiement commande Online {order.reference}",
    ))


def record_order_sale(*, order: OnlineOrder, db: Session) -> Sale | None:
    """Crée (ou complète) la vente du Shop d'une commande terminée."""
    if order.status != "completed":
        return None
    existing = _find_sale(order, db)
    if existing is not None:
        _add_payment(order, existing, db)
        return existing

    items = (
        db.query(OnlineOrderItem)
        .filter(OnlineOrderItem.merchant_id == order.merchant_id,
                OnlineOrderItem.order_id == order.id)
        .order_by(OnlineOrderItem.id)
        .all()
    )
    if not items:
        return None
    costs = {
        row.id: int(row.purchase_price or 0)
        for row in db.query(Product.id, Product.purchase_price).filter(
            Product.merchant_id == order.merchant_id,
            Product.id.in_(sorted({item.product_id for item in items})),
        )
    }
    total = sum(int(item.line_total) for item in items)
    sale = Sale(
        merchant_id=order.merchant_id,
        sale_number=_next_sale_number(order.merchant_id, db),
        offline_sale_id=sale_key(order.id),
        customer_id=None,
        total_amount=total, paid_amount=0, remaining_amount=total,
        status="credit", due_date=date.today(),
    )
    db.add(sale)
    db.flush()
    for item in items:
        db.add(SaleItem(
            sale_id=sale.id, product_id=item.product_id, quantity=int(item.quantity),
            unit_price=int(item.unit_price_snapshot),
            unit_cost_snapshot=costs.get(item.product_id, 0),
            line_total=int(item.line_total), paid_amount=0,
            remaining_amount=int(item.line_total), status="credit",
        ))
    db.flush()

    shop_id = _fulfilment_shop_id(order, db)
    if shop_id is not None:
        # Rattache la vente à la boutique de préparation, comme le fait le Shop pour ses ventes.
        db.add(ShopOperation(
            merchant_id=order.merchant_id, shop_id=shop_id,
            entity_type="sale", entity_id=sale.id,
        ))
    db.add(TransactionEvent(
        merchant_id=order.merchant_id, entity_type="sale", entity_id=sale.id,
        event_type="created", amount_signed=total,
        note=f"Commande Online {order.reference}",
    ))
    _add_payment(order, sale, db)
    return sale
