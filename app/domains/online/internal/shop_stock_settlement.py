"""Finalisation d'une commande Online : sortie du stock de la boutique du Shop.

Service d'intégration explicite (CDC §7) : appelé dans la transaction de
`update_order_status` au passage à « completed », jamais en dehors.

- Une seule sortie par commande et par produit (idempotent : mouvement unique).
- Verrou de ligne sur ShopInventory, dans l'ordre des produits ; stock jamais négatif.
- Mouvement d'audit `online_sale_out` rattaché à la commande.
- La réservation passe de `consumed` à `settled` : elle n'est plus déduite du disponible.
- Sans boutique du Shop : la sortie se fait sur Product.stock (même mouvement d'audit).
- Modes « quantité du jour » et « sur commande » : aucune sortie, réservation soldée.
- Vente au détail : si les kilos ouverts manquent, ouvre juste assez de sacs (comme la caisse).
- Boutique de préparation ambiguë ou invalide : refus, pour ne jamais sortir du mauvais stock.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.domains.core.public.detail_links import DetailLink, chain, family_available
from app.domains.core.public.stock import settle_reservations
from app.domains.online.internal.stock_policy import resolve_stock_policy
from app.models.product import Product
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement

MOVEMENT_TYPE = "online_sale_out"
REFERENCE_TYPE = "online_order"


class _Shelf:
    """Stock verrouillé où se prépare la commande : boutique du Shop, ou stock du produit.

    Colonnes explicites : Online ne dépend que de `stock`, jamais des colonnes que le Shop
    ajoute (ex. initial_stock), ce qui le rend déployable avant ou après le Shop.
    """

    def __init__(self, *, merchant_id: int, shop_id: int | None, products: dict[int, Product],
                 links: dict[int, DetailLink], db: Session):
        self.merchant_id, self.shop_id, self.products, self.links, self.db = merchant_id, shop_id, products, links, db
        if shop_id is None:
            self.levels = {pid: int(p.stock or 0) for pid, p in products.items()}
        else:
            rows = db.query(ShopInventory.product_id, ShopInventory.stock).filter(
                ShopInventory.merchant_id == merchant_id, ShopInventory.shop_id == shop_id,
                ShopInventory.product_id.in_(products),
            ).order_by(ShopInventory.product_id).with_for_update()
            self.levels = {pid: int(stock or 0) for pid, stock in rows}

    def take(self, product_id: int, quantity: int, *, order_id: int, note: str) -> None:
        on_hand = self.levels.get(product_id, 0)
        total = family_available(product_id, levels=self.levels, held={}, links=self.links)
        if product_id not in self.products or total < quantity:
            product = self.products.get(product_id)
            place = "Stock boutique" if self.shop_id is not None else "Stock"
            raise ValueError(
                f"{place} insuffisant pour {product.name if product else product_id} : "
                f"{total} en stock, {quantity} à sortir. Réapprovisionnez ou ajustez "
                "le stock avant de terminer la commande."
            )
        if on_hand < quantity:
            self._open(product_id, quantity - on_hand)
        self._move(product_id, -quantity, MOVEMENT_TYPE, REFERENCE_TYPE, order_id, note)

    def _open(self, product_id: int, needed: int) -> None:
        """Ouvre juste assez de sacs, avec les mêmes mouvements et le même coût que la caisse du Shop."""
        link = self.links[product_id]
        count = -(-needed // link.units)
        if self.levels.get(link.parent_id, 0) < count:
            self._open(link.parent_id, count - self.levels.get(link.parent_id, 0))
        parent, product = self.products[link.parent_id], self.products[product_id]
        produced = count * link.units
        note = f"Ouverture : {count} {parent.unit} de {parent.name} → {produced} {product.unit}"[:255]
        before = max(0, self.levels.get(product_id, 0))
        self._move(link.parent_id, -count, "detail_open_out", "product_detail", link.id, note)
        self._move(product_id, produced, "detail_open_in", "product_detail", link.id, note)
        cost = count * int(parent.purchase_price or 0)
        if cost > 0:  # coût moyen pondéré, arrondi au franc
            weight = before + produced
            product.purchase_price = (2 * (before * int(product.purchase_price or 0) + cost) + weight) // (2 * weight)

    def _move(self, product_id: int, delta: int, kind: str, reference: str, reference_id: int, note: str) -> None:
        exists = product_id in self.levels
        self.levels[product_id] = stock = self.levels.get(product_id, 0) + delta
        if self.shop_id is None:
            self.products[product_id].stock = stock
        elif exists:
            self.db.query(ShopInventory).filter(
                ShopInventory.merchant_id == self.merchant_id, ShopInventory.shop_id == self.shop_id,
                ShopInventory.product_id == product_id,
            ).update({ShopInventory.stock: stock}, synchronize_session=False)
        else:
            self.db.add(ShopInventory(merchant_id=self.merchant_id, shop_id=self.shop_id,
                                      product_id=product_id, stock=stock,
                                      threshold=int(self.products[product_id].threshold or 0)))
        movement = StockMovement(
            merchant_id=self.merchant_id, product_id=product_id, movement_type=kind, quantity=delta,
            reference_type=reference, reference_id=reference_id, note=note,
        )
        self.db.add(movement)
        self.db.flush()
        if self.shop_id is not None:
            # Rattache la sortie à sa boutique, comme le fait le Shop pour ses propres
            # mouvements : sans cela, Stock 360 l'ignore et affiche un « écart » fantôme.
            self.db.add(ShopOperation(
                merchant_id=self.merchant_id, shop_id=self.shop_id,
                entity_type="stock_movement", entity_id=movement.id,
            ))


def settle_order_stock(
    *, merchant_id: int, order_id: int, order_reference: str,
    quantities: dict[int, int], db: Session,
) -> dict:
    if not quantities:
        return {"settled": False, "reason": "no_items"}

    policies = {
        pid: resolve_stock_policy(merchant_id=merchant_id, product_id=pid, db=db)
        for pid in quantities
    }
    # Seuls les produits en « stock suivi » sortent du stock ; « quantité du jour » et
    # « sur commande » n'ont rien à décrémenter (leur réservation est simplement soldée).
    tracked = {pid: q for pid, q in quantities.items() if policies[pid].mode == "tracked"}
    if any(policies[pid].fail_closed for pid in tracked):
        raise ValueError(
            "Boutique de préparation non configurée ou invalide : choisissez la boutique "
            "qui prépare les commandes Online avant de terminer cette commande."
        )

    already = {
        row.product_id
        for row in db.query(StockMovement.product_id).filter(
            StockMovement.merchant_id == merchant_id,
            StockMovement.reference_type == REFERENCE_TYPE,
            StockMovement.reference_id == order_id,
            StockMovement.movement_type == MOVEMENT_TYPE,
        )
    }
    todo = {pid: qty for pid, qty in tracked.items() if pid not in already}

    links = next((policy.links for policy in policies.values() if policy.mode == "tracked"), {})
    shop_id = next((policies[pid].shop_id for pid in todo), None)
    needed = sorted({member for pid in todo for member in chain(pid, links)})
    products = {
        p.id: p for p in db.query(Product).filter(
            Product.merchant_id == merchant_id, Product.id.in_(needed)).order_by(Product.id)
        .populate_existing().with_for_update()
    }
    shelf = _Shelf(merchant_id=merchant_id, shop_id=shop_id, products=products, links=links, db=db)
    note = f"Commande Online {order_reference}" + (f" (boutique {shop_id})" if shop_id is not None else "")
    for product_id in sorted(todo):
        shelf.take(product_id, todo[product_id], order_id=order_id, note=note)
    settle_reservations(
        merchant_id=merchant_id, source_type="online_order", source_id=order_id, db=db,
    )
    done = sorted(todo)
    return {"settled": bool(todo), "shop_products": done if shop_id is not None else [],
            "product_stock": done if shop_id is None else [],
            "untracked": sorted(set(quantities) - set(tracked))}
