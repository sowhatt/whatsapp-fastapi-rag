"""Réception séparée des achats : approvisionner en une ou plusieurs fois.

Règles :
- on ne reçoit jamais plus que le reste à recevoir (achat − reçu − non livré) ;
- le stock et le coût moyen pondéré changent à la réception, sur la quantité reçue ;
- la dette fournisseur reste celle de la facture ;
- chaque réception est tracée (qui, quand, combien).
"""
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.purchase import Purchase
from app.models.purchase_item import PurchaseItem
from app.models.purchase_reception import PurchaseReception
from app.services.purchase_rules import weighted_average_cost

from app.services.stock_ledger import apply_stock_movement, lock_stock_rows
from app.services.shop_context_service import get_current_shop_id, get_effective_stock


def remaining_to_receive(item: PurchaseItem) -> int:
    return max(0, int(item.quantity) - int(item.received_quantity or 0) - int(item.undelivered_quantity or 0))


def _value_of(item: PurchaseItem, quantity_total: int) -> int:
    """Valeur (coût) de ``quantity_total`` unités de la ligne, arrondie au demi supérieur."""
    if item.quantity <= 0:
        return 0
    return int((Decimal(item.line_total) * quantity_total / item.quantity).quantize(Decimal("1"), rounding="ROUND_HALF_UP"))


def pending_by_purchase(db: Session, purchase_ids: list[int]) -> dict[int, int]:
    """Reste à approvisionner par achat (achats en réception séparée, non annulés)."""
    if not purchase_ids:
        return {}
    rows = (
        db.query(
            PurchaseItem.purchase_id,
            func.coalesce(
                func.sum(PurchaseItem.quantity - PurchaseItem.received_quantity - PurchaseItem.undelivered_quantity), 0
            ),
        )
        .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
        .filter(
            PurchaseItem.purchase_id.in_(purchase_ids),
            Purchase.reception_mode == "separate",
            Purchase.status != "cancelled",
        )
        .group_by(PurchaseItem.purchase_id)
        .all()
    )
    return {int(pid): max(0, int(total)) for pid, total in rows}


def _locked_items(db: Session, item_ids: list[int]) -> dict[int, tuple[PurchaseItem, Purchase]]:
    from app.models.purchase import Purchase as P
    from app.routers.purchases import _purchases_query

    allowed_ids = {p.id for p in _purchases_query(db).filter(P.id.in_(
        db.query(PurchaseItem.purchase_id).filter(PurchaseItem.id.in_(item_ids)))).all()}
    items = (
        db.query(PurchaseItem)
        .filter(PurchaseItem.id.in_(item_ids), PurchaseItem.purchase_id.in_(allowed_ids or [-1]))
        .order_by(PurchaseItem.id.asc())
        .with_for_update()
        .all()
    )
    purchases = {p.id: p for p in db.query(P).filter(P.id.in_({i.purchase_id for i in items})).all()}
    return {i.id: (i, purchases[i.purchase_id]) for i in items}


def receive_lines(db: Session, lines, *, can_set_price: bool) -> list[dict]:
    """Approvisionne des lignes d'achat (de un ou plusieurs achats). Retourne le détail."""
    ids = [line.purchase_item_id for line in lines]
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "Une ligne d'achat ne peut apparaître qu'une fois par réception")
    found = _locked_items(db, ids)
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(404, "Ligne d'achat introuvable dans cette boutique")

    # Contrôles avant toute écriture : tout ou rien.
    for line in lines:
        item, purchase = found[line.purchase_item_id]
        if purchase.status == "cancelled":
            raise HTTPException(400, "Cet achat est annulé")
        if purchase.reception_mode != "separate":
            raise HTTPException(400, "Cet achat est déjà entré en stock")
        left = remaining_to_receive(item)
        if line.quantity > left:
            raise HTTPException(400, f"Quantité trop élevée : il reste {left} à approvisionner sur cette ligne")

    products = {
        p.id: p
        for p in db.query(Product).filter(Product.id.in_({found[i][0].product_id for i in ids})).with_for_update().all()
    }
    lock_stock_rows(db, products.values())
    now = datetime.utcnow()
    shop_id = get_current_shop_id(db)
    result = []
    for line in lines:
        item, purchase = found[line.purchase_item_id]
        product = products[item.product_id]
        received_before = int(item.received_quantity or 0)
        value = _value_of(item, received_before + line.quantity) - _value_of(item, received_before)

        db.flush()
        stock_before = get_effective_stock(product, db, lock=True)
        product.purchase_price = weighted_average_cost(stock_before, product.purchase_price, line.quantity, value)
        # Le produit chargé est réaligné sur le stock de la boutique : sinon le flush
        # suivant (prix modifiés) réécrirait l'ancien stock dans l'inventaire.
        apply_stock_movement(
            db,
            product,
            line.quantity,
            movement_type="purchase_in",
            reference_type="purchase",
            reference_id=purchase.id,
            note=f"Réception de l'achat #{purchase.id}",
            realign_product=True,
        )
        item.received_quantity = received_before + line.quantity

        sale_price = None
        if line.sale_price is not None and can_set_price:
            if line.sale_price > 0:
                product.price = line.sale_price
                sale_price = line.sale_price
        db.add(PurchaseReception(
            merchant_id=purchase.merchant_id, shop_id=shop_id, purchase_id=purchase.id,
            purchase_item_id=item.id, product_id=product.id, quantity=line.quantity,
            kind="received", sale_price=sale_price, actor_user_id=db.info.get("pwa_user_id"), created_at=now,
        ))
        result.append({
            "purchase_item_id": item.id, "purchase_id": purchase.id, "product_id": product.id,
            "received": line.quantity, "remaining": remaining_to_receive(item), "sale_price": sale_price,
        })
    db.flush()
    return result


def mark_undelivered(db: Session, payload) -> dict:
    found = _locked_items(db, [payload.purchase_item_id])
    if payload.purchase_item_id not in found:
        raise HTTPException(404, "Ligne d'achat introuvable dans cette boutique")
    item, purchase = found[payload.purchase_item_id]
    if purchase.status == "cancelled":
        raise HTTPException(400, "Cet achat est annulé")
    if purchase.reception_mode != "separate":
        raise HTTPException(400, "Cet achat est déjà entré en stock")
    left = remaining_to_receive(item)
    if payload.quantity > left:
        raise HTTPException(400, f"Quantité trop élevée : il reste {left} à approvisionner sur cette ligne")
    item.undelivered_quantity = int(item.undelivered_quantity or 0) + payload.quantity
    db.add(PurchaseReception(
        merchant_id=purchase.merchant_id, shop_id=get_current_shop_id(db), purchase_id=purchase.id,
        purchase_item_id=item.id, product_id=item.product_id, quantity=payload.quantity,
        kind="undelivered", actor_user_id=db.info.get("pwa_user_id"), created_at=datetime.utcnow(),
    ))
    db.flush()
    unit = int(item.line_total / item.quantity) if item.quantity else 0
    return {
        "purchase_item_id": item.id, "purchase_id": purchase.id, "undelivered": payload.quantity,
        "remaining": remaining_to_receive(item), "to_recover_amount": unit * payload.quantity,
    }


def to_receive(db: Session) -> list[dict]:
    """Marchandise achetée et pas encore approvisionnée, groupée par produit (achats les plus anciens d'abord)."""
    from app.routers.purchases import _purchases_query

    rows = (
        db.query(PurchaseItem, Purchase)
        .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
        .filter(
            Purchase.id.in_(_purchases_query(db).with_entities(Purchase.id)),
            Purchase.reception_mode == "separate",
            Purchase.status != "cancelled",
            (PurchaseItem.quantity - PurchaseItem.received_quantity - PurchaseItem.undelivered_quantity) > 0,
        )
        .order_by(Purchase.created_at.asc(), PurchaseItem.id.asc())
        .all()
    )
    names = {p.id: p for p in db.query(Product).filter(Product.id.in_({i.product_id for i, _ in rows} or [-1])).all()}
    grouped: dict[int, dict] = {}
    for item, purchase in rows:
        product = names.get(item.product_id)
        entry = grouped.setdefault(item.product_id, {
            "product_id": item.product_id, "name": product.name if product else f"Produit #{item.product_id}",
            "unit": product.unit if product else None, "price": product.price if product else 0,
            "total": 0, "lines": [],
        })
        left = remaining_to_receive(item)
        entry["total"] += left
        entry["lines"].append({
            "purchase_item_id": item.id, "purchase_id": purchase.id, "pending": left,
            "ordered": item.quantity, "received": item.received_quantity, "unit_cost": item.unit_cost,
            "created_at": purchase.created_at.isoformat() if purchase.created_at else None,
            "supplier_id": purchase.supplier_id,
        })
    return list(grouped.values())
