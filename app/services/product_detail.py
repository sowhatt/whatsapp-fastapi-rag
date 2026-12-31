"""Vente au détail : un produit « détail » (kg) sort d'un produit « gros » (sac).

Règles :
- chaque produit garde son propre stock, en nombre entier ;
- quand le détail manque, le stock ouvre juste assez d'unités du gros (voir
  `stock_ledger`), dans la même transaction que la vente ;
- le stock vendable du détail = son stock + (stock vendable du gros × contenance).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.tenant import get_current_merchant
from app.models.product import Product
from app.models.product_detail_link import ProductDetailLink

MAX_DEPTH = 3  # sac -> kg -> demi-kg


def link_of(db: Session, product_id: int) -> ProductDetailLink | None:
    query = db.query(ProductDetailLink).filter(ProductDetailLink.product_id == product_id)
    merchant_id = get_current_merchant(db)
    if merchant_id is not None:
        query = query.filter(ProductDetailLink.merchant_id == merchant_id)
    return query.first()


def links_by_product(db: Session, merchant_id: int) -> dict[int, ProductDetailLink]:
    return {
        link.product_id: link
        for link in db.query(ProductDetailLink).filter(ProductDetailLink.merchant_id == merchant_id)
    }


def ancestors(db: Session, product: Product) -> list[tuple[ProductDetailLink, Product]]:
    """Du plus proche au plus lointain : [(lien, produit en gros), …]."""
    found: list[tuple[ProductDetailLink, Product]] = []
    current = product
    for _ in range(MAX_DEPTH):
        link = link_of(db, current.id)
        if link is None:
            break
        parent = db.get(Product, link.parent_product_id)
        if parent is None:
            break
        found.append((link, parent))
        current = parent
    return found


def sellable_stock(db: Session, product: Product) -> int:
    """Stock vendable : le détail déjà ouvert plus ce que contiennent les unités fermées."""
    from app.services.service_desk import ALWAYS_AVAILABLE, is_service
    from app.services.shop_context_service import get_effective_stock

    if is_service(db, product.id):
        return ALWAYS_AVAILABLE
    total = int(get_effective_stock(product, db) or 0)
    factor = 1
    for link, parent in ancestors(db, product):
        factor *= link.units_per_parent
        total += factor * int(get_effective_stock(parent, db) or 0)
    return total


def sellable_from_levels(
    product_id: int, levels: dict[int, int], links: dict[int, ProductDetailLink]
) -> int:
    """Même calcul que `sellable_stock`, à partir de stocks déjà chargés."""
    total, factor, current = int(levels.get(product_id, 0)), 1, product_id
    for _ in range(MAX_DEPTH):
        link = links.get(current)
        if link is None:
            break
        factor *= link.units_per_parent
        current = link.parent_product_id
        total += factor * int(levels.get(current, 0))
    return total


def depth_below(product_id: int, links: dict[int, ProductDetailLink]) -> int:
    children = [pid for pid, link in links.items() if link.parent_product_id == product_id]
    return 1 + max(depth_below(pid, links) for pid in children) if children else 0


def depth_above(product_id: int, links: dict[int, ProductDetailLink]) -> int:
    depth = 0
    while product_id in links and depth <= MAX_DEPTH:
        product_id = links[product_id].parent_product_id
        depth += 1
    return depth


def is_above(candidate_id: int, product_id: int, links: dict[int, ProductDetailLink]) -> bool:
    """Vrai si `candidate_id` est `product_id` ou l'un des produits en gros dont il sort."""
    for _ in range(MAX_DEPTH + 1):
        if candidate_id == product_id:
            return True
        if product_id not in links:
            return False
        product_id = links[product_id].parent_product_id
    return False


def unit_cost_from_parent(parent_cost: int | None, units_per_parent: int) -> int:
    return (2 * int(parent_cost or 0) + units_per_parent) // (2 * units_per_parent)
