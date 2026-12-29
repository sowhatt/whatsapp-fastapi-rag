"""Historique ligne à ligne des mouvements de stock d'un produit, pour la boutique active.

Lecture seule. Même périmètre que Stock 360 (mouvements rattachés à la boutique par
`shop_operations`, directement ou via leur vente ou leur achat) : la liste retombe donc
sur les colonnes de Stock 360.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.sale import Sale
from app.models.shop_inventory import ShopInventory

_LABELS = {
    "sale_out": "Vente comptoir",
    "online_sale_out": "Vente Online",
    "sale_cancel_reversal": "Annulation de vente",
    "purchase_in": "Achat reçu",
    "purchase_cancel_reversal": "Annulation d'achat",
    "restock_in": "Réapprovisionnement",
    "inventory_adjustment": "Ajustement",
    "detail_open_out": "Ouverture pour le détail",
    "detail_open_in": "Détail ouvert",
}

_HISTORY_SQL = text(
    """
    SELECT sm.id, sm.created_at, sm.movement_type, sm.quantity,
           sm.reference_type, sm.reference_id, sm.note
    FROM stock_movements sm
    JOIN products p
      ON p.id = sm.product_id
     AND p.merchant_id = :merchant_id
    WHERE sm.product_id = :product_id
      AND EXISTS (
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
    ORDER BY sm.created_at ASC, sm.id ASC
    """
)


@dataclass
class StockHistoryLine:
    id: int
    created_at: datetime | None
    movement_type: str
    label: str
    quantity: int
    reference_type: str
    reference_id: int
    reference_label: str | None
    note: str | None
    balance_after: int


@dataclass
class StockHistory:
    product_id: int
    product_name: str
    unit: str | None
    current_stock: int
    initial_stock: int
    initial_stock_source: str
    net_movements: int
    gap: int
    total_lines: int
    lines: list[StockHistoryLine]


def movement_label(movement_type: str, quantity: int) -> str:
    label = _LABELS.get(movement_type)
    if label:
        return label
    return "Autre entrée" if quantity > 0 else "Autre sortie"


def get_stock_history(
    *, merchant_id: int, shop_id: int, product_id: int, db: Session, limit: int = 200,
) -> StockHistory | None:
    product = (
        db.query(Product)
        .filter(Product.merchant_id == merchant_id, Product.id == product_id)
        .first()
    )
    if product is None:
        return None

    inventory = (
        db.query(ShopInventory)
        .filter(
            ShopInventory.merchant_id == merchant_id,
            ShopInventory.shop_id == shop_id,
            ShopInventory.product_id == product_id,
        )
        .first()
    )
    current_stock = int(inventory.stock or 0) if inventory is not None else 0

    rows = list(db.execute(
        _HISTORY_SQL,
        {"merchant_id": merchant_id, "shop_id": shop_id, "product_id": product_id},
    ).mappings())
    net = sum(int(row["quantity"] or 0) for row in rows)

    declared = inventory.initial_stock if inventory is not None else None
    if declared is not None:
        initial, source = int(declared), "declared"
        gap = current_stock - (initial + net)
    else:
        initial, source = current_stock - net, "reconstructed"
        gap = 0

    wanted_sales = sorted({int(r["reference_id"]) for r in rows if r["reference_type"] == "sale"})
    sale_numbers: dict[int, int] = {}
    if wanted_sales:
        sale_numbers = {
            int(row.id): int(row.sale_number if row.sale_number is not None else row.id)
            for row in db.query(Sale.id, Sale.sale_number).filter(
                Sale.merchant_id == merchant_id, Sale.id.in_(wanted_sales),
            )
        }

    lines: list[StockHistoryLine] = []
    balance = initial
    for row in rows:
        quantity = int(row["quantity"] or 0)
        balance += quantity
        movement_type = str(row["movement_type"] or "")
        reference_type = str(row["reference_type"] or "")
        reference_id = int(row["reference_id"])
        reference_label = None
        if reference_type == "sale" and reference_id in sale_numbers:
            reference_label = f"Vente n°{sale_numbers[reference_id]}"
        elif reference_type == "purchase":
            reference_label = f"Achat n°{reference_id}"
        created_at = row["created_at"]
        if isinstance(created_at, str):  # SQLite (tests) renvoie du texte
            created_at = datetime.fromisoformat(created_at)
        lines.append(StockHistoryLine(
            id=int(row["id"]), created_at=created_at, movement_type=movement_type,
            label=movement_label(movement_type, quantity), quantity=quantity,
            reference_type=reference_type, reference_id=reference_id,
            reference_label=reference_label, note=row["note"], balance_after=balance,
        ))

    total_lines = len(lines)
    lines = list(reversed(lines))[: max(1, int(limit))]
    return StockHistory(
        product_id=int(product.id), product_name=product.name, unit=product.unit,
        current_stock=current_stock, initial_stock=initial, initial_stock_source=source,
        net_movements=net, gap=gap, total_lines=total_lines, lines=lines,
    )
