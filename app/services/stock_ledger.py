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
from app.models.stock_movement import StockMovement
from app.services.shop_context_service import (
    adjust_stock,
    get_current_shop_id,
    get_current_user_id,
    get_effective_stock,
    record_shop_operation,
)

# Références déjà rattachées à la boutique par leur propre opération.
_ATTRIBUTED_BY_PARENT = frozenset({"sale", "purchase"})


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
    for product in sorted(products, key=lambda p: p.id):
        if product.id in seen:
            continue
        seen.add(product.id)
        get_effective_stock(product, db, lock=True)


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
