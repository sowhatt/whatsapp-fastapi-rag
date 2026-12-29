from datetime import datetime
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.shop_inventory import ShopInventory
from app.services.inventory_intelligence_service import (
    get_inventory_intelligence,
    traffic_light,
)


@dataclass
class Stock360Item:
    product_id: int
    product_name: str
    unit: str | None

    initial_stock: int
    initial_stock_source: str

    purchase_in: int
    restock_in: int
    other_entries: int

    sale_out: int
    other_exits: int

    adjustments: int
    net_movements: int

    current_stock: int
    threshold: int

    sold_30d: int
    days_of_cover: float | None
    status: str
    traffic_light: str

    purchase_price: int
    price: int

    cost_value: int
    retail_value: int
    potential_margin: int

    target_stock: int
    recommended_quantity: int

    sale_cancellations: int = 0
    purchase_cancellations: int = 0

    # Écart non expliqué : stock actuel − (stock initial déclaré + mouvements).
    # Non nul = le stock a changé sans mouvement tracé (ancienne correction
    # manuelle, casse, vol, erreur de saisie).
    unexplained_gap: int = 0

    # products.created_at (migration 009) : base du statut « new ».
    created_at: datetime | None = None


_MOVEMENT_TOTALS_SQL = text(
    """
    -- Agrégation en SQL (S7) : un total par produit et type de mouvement,
    -- limité aux mouvements de la boutique (opérations de la boutique,
    -- ventes et achats de la boutique).
    SELECT
        sm.product_id,
        sm.movement_type,
        SUM(sm.quantity) AS quantity,
        SUM(GREATEST(sm.quantity, 0)) AS positive_quantity,
        SUM(LEAST(sm.quantity, 0)) AS negative_quantity
    FROM stock_movements sm
    JOIN products p
      ON p.id = sm.product_id
     AND p.merchant_id = :merchant_id
    WHERE
        EXISTS (
            SELECT 1 FROM shop_operations so
            WHERE so.merchant_id = :merchant_id
              AND so.shop_id = :shop_id
              AND (
                    (so.entity_type = 'stock_movement' AND so.entity_id = sm.id)
                 OR (sm.reference_type = 'sale'
                     AND so.entity_type = 'sale'
                     AND so.entity_id = sm.reference_id)
                 OR (sm.reference_type = 'purchase'
                     AND so.entity_type = 'purchase'
                     AND so.entity_id = sm.reference_id)
              )
        )
    GROUP BY sm.product_id, sm.movement_type
    """
)


def _movement_totals(
    *,
    merchant_id: int,
    shop_id: int,
    db: Session,
) -> dict[int, dict[str, tuple[int, int, int]]]:
    totals: dict[int, dict[str, tuple[int, int, int]]] = {}
    for row in db.execute(
        _MOVEMENT_TOTALS_SQL,
        {"merchant_id": merchant_id, "shop_id": shop_id},
    ).mappings():
        totals.setdefault(int(row["product_id"]), {})[
            str(row["movement_type"] or "")
        ] = (
            int(row["quantity"] or 0),
            int(row["positive_quantity"] or 0),
            int(row["negative_quantity"] or 0),
        )
    return totals


def get_stock_360(
    *,
    merchant_id: int,
    shop_id: int,
    db: Session,
    target_cover_days: int = 30,
    safety_days: int = 7,
) -> list[Stock360Item]:
    products = (
        db.query(Product)
        .filter(Product.merchant_id == merchant_id)
        .order_by(Product.name.asc())
        .all()
    )

    if not products:
        return []

    product_ids = [
        int(product.id)
        for product in products
    ]

    inventory_rows = (
        db.query(ShopInventory)
        .filter(
            ShopInventory.merchant_id == merchant_id,
            ShopInventory.shop_id == shop_id,
            ShopInventory.product_id.in_(product_ids),
        )
        .all()
    )

    inventories = {
        int(row.product_id): row
        for row in inventory_rows
    }

    totals_by_product = _movement_totals(
        merchant_id=merchant_id,
        shop_id=shop_id,
        db=db,
    )

    metrics = get_inventory_intelligence(
        merchant_id=merchant_id,
        shop_id=shop_id,
        db=db,
        target_cover_days=target_cover_days,
        safety_days=safety_days,
    )

    metric_by_product = {
        int(metric.product_id): metric
        for metric in metrics
    }

    result: list[Stock360Item] = []

    for product in products:
        product_id = int(product.id)

        inventory = inventories.get(product_id)

        # Un produit du catalogue que cette boutique ne référence pas
        # (ni stock, ni mouvement) n'est pas « en rupture » ici : on l'écarte.
        if inventory is None and not totals_by_product.get(product_id):
            continue

        current_stock = (
            int(inventory.stock or 0)
            if inventory is not None
            else 0
        )

        threshold = (
            int(inventory.threshold or 0)
            if inventory is not None
            else int(product.threshold or 0)
        )

        purchase_in = 0
        purchase_cancellations = 0
        restock_in = 0
        other_entries = 0

        sale_out = 0
        sale_cancellations = 0
        other_exits = 0

        adjustments = 0
        net_movements = 0

        for movement_type, (
            quantity,
            positive,
            negative,
        ) in totals_by_product.get(product_id, {}).items():
            net_movements += quantity

            if movement_type == "purchase_in":
                purchase_in += positive

            elif movement_type == "purchase_cancel_reversal":
                purchase_cancellations += -negative

            elif movement_type == "restock_in":
                restock_in += positive

            # Les ventes de la boutique en ligne (Whatzabi Online) comptent comme des ventes.
            elif movement_type in {"sale_out", "online_sale_out"}:
                sale_out += -negative

            elif movement_type == "sale_cancel_reversal":
                sale_cancellations += positive

            elif movement_type == "inventory_adjustment":
                adjustments += quantity

            else:
                other_entries += positive
                other_exits += -negative

        # S6 : une vente annulée n'est ni une vente ni une « autre entrée » :
        # ventes et achats sont nets, les annulations sont exposées à part.
        sale_out = max(0, sale_out - sale_cancellations)
        purchase_in = max(0, purchase_in - purchase_cancellations)

        declared_initial_stock = (
            inventory.initial_stock
            if inventory is not None
            else None
        )

        unexplained_gap = 0

        if declared_initial_stock is not None:
            initial_stock = int(
                declared_initial_stock
            )
            initial_stock_source = "declared"
            unexplained_gap = (
                current_stock - (initial_stock + net_movements)
            )
        else:
            initial_stock = (
                current_stock
                - net_movements
            )
            initial_stock_source = "reconstructed"

        metric = metric_by_product.get(
            product_id
        )

        sold_30d = (
            int(metric.sold_30d)
            if metric is not None
            else 0
        )

        days_of_cover = (
            metric.days_of_cover
            if metric is not None
            else None
        )

        status = (
            str(metric.status)
            if metric is not None
            else "unknown"
        )

        target_stock = (
            int(metric.target_stock)
            if metric is not None
            else 0
        )

        recommended_quantity = (
            int(metric.recommended_quantity)
            if metric is not None
            else 0
        )

        purchase_price = int(
            product.purchase_price or 0
        )

        price = int(
            product.price or 0
        )

        cost_value = (
            current_stock
            * purchase_price
        )

        retail_value = (
            current_stock
            * price
        )

        potential_margin = (
            retail_value
            - cost_value
        )

        result.append(
            Stock360Item(
                product_id=product_id,
                product_name=str(product.name),
                unit=product.unit,

                initial_stock=initial_stock,
                initial_stock_source=initial_stock_source,

                purchase_in=purchase_in,
                restock_in=restock_in,
                other_entries=other_entries,

                sale_out=sale_out,
                other_exits=other_exits,

                adjustments=adjustments,
                net_movements=net_movements,

                current_stock=current_stock,
                threshold=threshold,

                sold_30d=sold_30d,
                days_of_cover=days_of_cover,
                status=status,

                traffic_light=traffic_light(
                    stock=(
                        metric.sellable_stock
                        if metric is not None and metric.sellable_stock is not None
                        else current_stock
                    ),
                    threshold=threshold,
                    days_of_cover=days_of_cover,
                    recommended_quantity=recommended_quantity,
                    status=status,
                ),

                purchase_price=purchase_price,
                price=price,

                cost_value=cost_value,
                retail_value=retail_value,
                potential_margin=potential_margin,

                target_stock=target_stock,
                recommended_quantity=
                    recommended_quantity,

                sale_cancellations=sale_cancellations,
                purchase_cancellations=purchase_cancellations,
                unexplained_gap=unexplained_gap,
                created_at=getattr(product, "created_at", None),
            )
        )

    priority = {
        "red": 0,
        "orange": 1,
        "purple": 2,
        "green": 3,
    }

    result.sort(
        key=lambda item: (
            priority.get(
                item.traffic_light,
                99,
            ),
            item.product_name.lower(),
        )
    )

    return result
