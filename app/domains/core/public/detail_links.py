"""Vente au détail du Shop (1 sac = 50 kg), vue par Online.

La table `product_detail_links` appartient au Shop (sa migration 020). Online la lit par
colonnes explicites et marche sans elle : il peut être déployé avant ou après le Shop.

Un produit au détail vend son propre stock, puis ce que contiennent les unités fermées du
produit en gros. Même calcul que `product_detail.sellable_from_levels` dans le Shop, moins
les commandes en ligne déjà réservées dans toute la famille (sac, kg, demi-kg).
"""
from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import column, inspect, select, table, text
from sqlalchemy.orm import Session

from app.models.product import Product

MAX_DEPTH = 3  # sac -> kg -> demi-kg

_links = table("product_detail_links", *(column(name) for name in (
    "id", "merchant_id", "parent_product_id", "product_id", "units_per_parent")))
_ready: set[str] = set()  # bases où la table a déjà été vue (elle n'est jamais retirée à chaud)


class DetailLink(NamedTuple):
    id: int
    parent_id: int
    units: int


def _table_ready(db: Session) -> bool:
    bind = db.get_bind()
    key = str(bind.engine.url)
    if key in _ready and bind.dialect.name == "postgresql":
        return True
    if bind.dialect.name == "postgresql":
        # Une lecture refusée annulerait la transaction de la commande : on demande d'abord.
        ready = bool(db.execute(text(
            "SELECT has_table_privilege(to_regclass('product_detail_links'), 'SELECT')")).scalar())
    else:
        ready = inspect(db.connection()).has_table("product_detail_links")
    if ready:
        _ready.add(key)
    return ready


def detail_links(*, merchant_id: int, db: Session) -> dict[int, DetailLink]:
    """{produit au détail: lien vers son produit en gros} ; vide si le Shop n'a pas cette fonction."""
    if not _table_ready(db):
        return {}
    c = _links.c
    rows = db.execute(select(c.product_id, c.id, c.parent_product_id, c.units_per_parent)
                      .where(c.merchant_id == merchant_id))
    return {row[0]: DetailLink(*row[1:]) for row in rows}


def chain(product_id: int, links: dict[int, DetailLink]) -> list[int]:
    """Le produit puis ses produits en gros, du plus proche au plus lointain."""
    found = [product_id]
    while found[-1] in links and len(found) <= MAX_DEPTH:
        found.append(links[found[-1]].parent_id)
    return found


def family(product_id: int, links: dict[int, DetailLink]) -> list[int]:
    """Tous les produits qui partagent un stock, du plus petit (demi-kg) au plus gros (sac)."""
    root = chain(product_id, links)[-1]
    members = {pid for pid in links if chain(pid, links)[-1] == root} | {root}
    return sorted(members, key=lambda pid: (-len(chain(pid, links)), pid))


def family_available(
    product_id: int, *, levels: dict[int, int], held: dict[int, int], links: dict[int, DetailLink],
) -> int:
    """Encore vendable : stocks de la famille moins ses commandes réservées.

    Une réservation de kilos plus grande que les kilos ouverts retient des sacs entiers :
    ils ne sont donc plus proposés à la vente.
    """
    left = {pid: int(levels.get(pid) or 0) - int(held.get(pid) or 0) for pid in family(product_id, links)}
    for pid in list(left):  # du plus petit au plus gros
        if left[pid] < 0 and pid in links:
            _, parent_id, units = links[pid]
            opened = -(left[pid] // units)
            left[parent_id] -= opened
            left[pid] += opened * units
    total, factor = 0, 1
    for pid in chain(product_id, links):
        total += factor * left[pid]
        factor *= links[pid].units if pid in links else 1
    return max(0, total)


def lock_families(*, merchant_id: int, product_ids, db: Session) -> None:
    """Verrouille d'un coup, dans l'ordre, les produits qui partagent un stock avec ceux-ci.

    Sans cela, deux acheteurs pourraient réserver en même temps le même sac, l'un entier et
    l'autre au kilo. Sans produit au détail, rien n'est verrouillé ici.
    """
    links = detail_links(merchant_id=merchant_id, db=db)
    if not links:
        return
    ids = {pid for product_id in product_ids for pid in family(product_id, links)}
    db.query(Product.id).filter(Product.merchant_id == merchant_id, Product.id.in_(ids | set(product_ids))
                                ).order_by(Product.id).with_for_update().all()
