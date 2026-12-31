"""Écrivain unique du stock (T1).

Toute variation de stock passe par ici. Pour une boutique :

    stock courant == stock initial + somme des mouvements du journal

Règles :
- le verrou de ligne (SELECT ... FOR UPDATE) est pris AVANT de lire le stock :
  un écart n'est jamais calculé sur une lecture périmée ;
- une correction vers un niveau cible est convertie en delta sous verrou, jamais
  en remplacement de valeur ;
- le stock et son mouvement sont écrits ensemble dans la même transaction ;
- un stock négatif est refusé (ValueError, comme `adjust_stock`).

T2 (migration 019) : chaque mouvement porte désormais sa boutique, son auteur, l'heure
de l'ÉVÉNEMENT (`occurred_at`, distincte de l'heure d'insertion) et, si l'appelant en
fournit une, une clé d'idempotence : rejouer la même clé ne crée jamais un second
mouvement. Les mouvements antérieurs gardent ces colonnes vides.
Un mouvement de vente ou d'achat reste aussi rattaché à la boutique par la vente ou
l'achat lui-même (c'est ainsi que Stock 360 lit l'historique).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.db.tenant import get_current_merchant
from app.models.product import Product
from app.services.service_desk import is_service
from app.models.stock_movement import StockMovement
from app.services.product_detail import ancestors, link_of
from app.services.shop_context_service import (
    adjust_stock,
    get_current_shop_id,
    get_current_user_id,
    get_effective_stock,
    record_shop_operation,
)

# Références déjà rattachées à la boutique par leur propre opération.
_ATTRIBUTED_BY_PARENT = frozenset({"sale", "purchase"})

# Sorties qui peuvent ouvrir une unité du produit en gros (vente, ou ouverture en cascade).
# Un comptage ou une annulation d'achat ne doit jamais ouvrir un sac.
_OPENS_PARENT = frozenset({"sale_out", "detail_open_out"})


@dataclass(frozen=True)
class StockChange:
    before: int
    after: int
    delta: int
    movement: StockMovement | None


def lock_stock_rows(db: Session, products: Iterable[Product]) -> None:
    """Verrouille les lignes de stock dans un ordre fixe (par id de produit).

    Deux opérations qui touchent les mêmes produits dans un ordre différent
    ([A, B] et [B, A]) ne peuvent alors plus se bloquer mutuellement.
    """
    db.flush()
    seen: set[int] = set()
    for product in sorted(_with_parents(db, products), key=lambda p: p.id):
        if product.id in seen:
            continue
        seen.add(product.id)
        get_effective_stock(product, db, lock=True)


def _with_parents(db: Session, products: Iterable[Product]) -> list[Product]:
    """Ajoute les produits en gros qu'une vente au détail pourrait devoir ouvrir."""
    family: list[Product] = []
    for product in products:
        family.append(product)
        family.extend(parent for _link, parent in ancestors(db, product))
    return family


def open_parent_units(db: Session, product: Product, needed: int, *, occurred_at: datetime | None = None) -> int:
    """Ouvre juste assez d'unités du produit en gros pour obtenir `needed` unités de détail.

    Écrit deux mouvements (sortie du gros, entrée du détail) dans la transaction en cours et
    reporte le coût d'achat. Renvoie le nombre d'unités ouvertes, 0 si le produit n'est pas
    relié à un produit en gros. Lève ValueError si le gros ne suffit pas.
    """
    link = link_of(db, product.id)
    if link is None or needed <= 0:
        return 0
    parent = db.get(Product, link.parent_product_id)
    if parent is None:
        return 0
    count = -(-needed // link.units_per_parent)
    produced = count * link.units_per_parent
    note = f"Ouverture : {count} {parent.unit} de {parent.name} → {produced} {product.unit}"[:255]
    apply_stock_movement(
        db, parent, -count, movement_type="detail_open_out", reference_type="product_detail",
        reference_id=link.id, note=note, occurred_at=occurred_at,
    )
    change = apply_stock_movement(
        db, product, produced, movement_type="detail_open_in", reference_type="product_detail",
        reference_id=link.id, note=note, occurred_at=occurred_at, realign_product=True,
    )
    if int(parent.purchase_price or 0) > 0:
        from app.services.purchase_rules import weighted_average_cost

        product.purchase_price = weighted_average_cost(
            change.before, product.purchase_price, produced, count * int(parent.purchase_price)
        )
        db.flush()
    return count


def _realign_loaded_product(product: Product, new_stock: int, db: Session) -> None:
    """Réaligne le produit chargé sur le stock de la boutique (surcouche).

    Sans cela, un flush ultérieur du produit (prix modifié, par exemple) pourrait
    réécrire un ancien stock dans l'inventaire.
    """
    if get_current_shop_id(db) is None:
        return
    product.__dict__["_whatzabi_shop_stock_snapshot"] = new_stock
    set_committed_value(product, "stock", new_stock)


def apply_stock_movement(
    db: Session,
    product: Product,
    delta: int,
    *,
    movement_type: str,
    reference_type: str,
    reference_id: int,
    note: str | None = None,
    created_at: datetime | None = None,
    occurred_at: datetime | None = None,
    idempotency_key: str | None = None,
    realign_product: bool = False,
) -> StockChange:
    """Applique un delta de stock et écrit son mouvement, sous verrou.

    Lève ValueError si le stock deviendrait négatif (rien n'est écrit).
    `occurred_at` : heure de l'événement (vente hors ligne synchronisée plus tard, par exemple).
    `idempotency_key` : si un mouvement de ce commerçant porte déjà cette clé, rien n'est
    appliqué et le mouvement existant est renvoyé (delta 0).
    `realign_product` réaligne l'objet produit chargé sur le nouveau stock de la
    boutique : réservé aux flux qui modifient ensuite le produit dans la même
    requête (réception d'achat avec prix moyen).
    """
    delta = int(delta)
    db.flush()
    if is_service(db, product.id):
        # Une prestation n'a pas de stock : la vendre ou l'annuler ne bouge rien.
        return StockChange(before=0, after=0, delta=0, movement=None)
    before = get_effective_stock(product, db, lock=True)
    merchant_id = get_current_merchant(db) or getattr(product, "merchant_id", None)
    if idempotency_key:
        # Après le verrou : deux requêtes simultanées avec la même clé se succèdent.
        existing = (
            db.query(StockMovement)
            .filter(
                StockMovement.merchant_id == merchant_id,
                StockMovement.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing is not None:
            return StockChange(before=before, after=before, delta=0, movement=existing)
    if delta == 0:
        return StockChange(before=before, after=before, delta=0, movement=None)

    if delta < 0 and before < -delta and movement_type in _OPENS_PARENT:
        # Détail insuffisant : on ouvre le nombre de sacs nécessaire avant de sortir le détail.
        if open_parent_units(db, product, -delta - before, occurred_at=occurred_at or created_at):
            before = get_effective_stock(product, db, lock=True)

    after = adjust_stock(product, delta, db)

    fields = dict(
        merchant_id=merchant_id,
        product_id=product.id,
        movement_type=movement_type,
        quantity=delta,
        reference_type=reference_type,
        reference_id=reference_id,
        note=note,
        shop_id=get_current_shop_id(db),
        user_id=get_current_user_id(db),
        idempotency_key=idempotency_key,
    )
    if created_at is not None:
        fields["created_at"] = created_at
    fields["occurred_at"] = occurred_at or created_at or datetime.utcnow()
    movement = StockMovement(**fields)
    db.add(movement)
    db.flush()

    if (
        get_current_shop_id(db) is not None
        and reference_type not in _ATTRIBUTED_BY_PARENT
    ):
        record_shop_operation("stock_movement", movement.id, db)

    if realign_product:
        _realign_loaded_product(product, after, db)
    return StockChange(before=before, after=after, delta=delta, movement=movement)


def set_stock_level(
    db: Session,
    product: Product,
    target: int,
    *,
    movement_type: str = "inventory_adjustment",
    reference_type: str = "inventory_adjustment",
    reference_id: int | None = None,
    note: str | None = None,
) -> StockChange:
    """Amène le stock à `target` : l'écart est calculé SOUS verrou, puis appliqué en delta.

    `note` peut contenir {before}, {after} et {delta}, remplacés par les valeurs
    lues sous verrou (gabarit écrit par le code, jamais un texte saisi).
    """
    target = int(target)
    if target < 0:
        raise ValueError("Le stock ne peut pas être négatif.")
    db.flush()
    before = get_effective_stock(product, db, lock=True)
    delta = target - before
    text = note.format(before=before, after=target, delta=delta) if note else None
    return apply_stock_movement(
        db,
        product,
        delta,
        movement_type=movement_type,
        reference_type=reference_type,
        reference_id=product.id if reference_id is None else reference_id,
        note=text,
    )
