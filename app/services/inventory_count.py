"""T2 — Service de comptage d'inventaire.

Règles (cahier des charges `claude/cdc-inventaire-avance.md`) :
- compter ne modifie JAMAIS le stock ; seul un ajustement APPROUVÉ, calculé en delta
  (compté - attendu à l'instant du comptage), appliqué UNE seule fois, passe par
  `stock_ledger.apply_stock_movement` ;
- stock attendu à l'instant T = stock actuel de la boutique - mouvements dont l'heure
  d'événement (`occurred_at`) est postérieure à T. Une vente faite avant T mais synchronisée
  après est donc comptée, une vente faite après T est conservée ;
- un produit non compté n'est jamais touché (jamais ramené à zéro) ;
- celui qui compte peut approuver : c'est enregistré (`self_approved`), jamais masqué.

Les fonctions ne font que `flush` : l'appelant valide (commit) la transaction, ou l'annule.
Si `apply_session` lève ValueError (stock négatif, ligne non décidée…), l'appelant doit
annuler la transaction : rien ne doit être validé à moitié.
Limite connue : le stock attendu ne tient compte que des mouvements portant `shop_id` ou
une trace `ShopOperation('stock_movement')`. Les mouvements de vente ou d'achat d'avant la
migration 019 ne sont rattachés à la boutique que par leur vente ou achat ; un comptage
démarré après le déploiement de T2 n'en rencontre pas après son heure.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import and_, exists, func, or_
from sqlalchemy.orm import Session

from app.db.tenant import get_current_merchant
from app.models.inventory_count import (
    SESSION_KINDS,
    InventoryLine,
    InventorySession,
)
from app.models.product import Product
from app.services.service_desk import service_ids
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.stock_movement import StockMovement
from app.services.shop_context_service import get_current_shop_id
from app.services.stock_ledger import StockChange, apply_stock_movement, lock_stock_rows

ADJUSTMENT_TYPE = "inventory_count_adjustment"
_COUNT_STATUSES = ("counted", "skipped", "not_found")


def _require_shop(db: Session) -> int:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise ValueError("Une boutique active est requise pour un comptage.")
    return shop_id


def _get_session(db: Session, session_id: int, *, lock: bool = False) -> InventorySession:
    shop_id = _require_shop(db)
    query = db.query(InventorySession).filter(InventorySession.id == session_id)
    if lock:
        query = query.with_for_update()
    session = query.first()
    # Le filtre multi-commerçant masque déjà les sessions des autres commerçants.
    if session is None or session.shop_id != shop_id:
        raise ValueError("Session de comptage introuvable.")
    return session


def _latest_lines(db: Session, session_id: int) -> dict[int, InventoryLine]:
    lines = (
        db.query(InventoryLine)
        .filter(InventoryLine.session_id == session_id)
        .order_by(InventoryLine.product_id, InventoryLine.attempt)
        .all()
    )
    latest: dict[int, InventoryLine] = {}
    for line in lines:           # le dernier essai de chaque produit l'emporte
        latest[line.product_id] = line
    return latest


def _movement_in_shop(shop_id: int):
    return or_(
        StockMovement.shop_id == shop_id,
        and_(
            StockMovement.shop_id.is_(None),
            exists().where(
                ShopOperation.entity_type == "stock_movement",
                ShopOperation.entity_id == StockMovement.id,
                ShopOperation.shop_id == shop_id,
            ),
        ),
    )


def expected_stock_at(db: Session, product_id: int, shop_id: int, at: datetime) -> int:
    """Stock de la boutique à l'instant `at` : stock actuel moins les mouvements postérieurs."""
    current = (
        db.query(ShopInventory.stock)
        .filter(ShopInventory.shop_id == shop_id, ShopInventory.product_id == product_id)
        .scalar()
    )
    after = (
        db.query(func.coalesce(func.sum(StockMovement.quantity), 0))
        .filter(
            StockMovement.product_id == product_id,
            func.coalesce(StockMovement.occurred_at, StockMovement.created_at) > at,
            _movement_in_shop(shop_id),
        )
        .scalar()
    )
    return int(current or 0) - int(after or 0)


def create_session(
    db: Session,
    *,
    kind: str,
    mode: str = "staff",
    blind: bool = True,
    product_ids: Iterable[int] | None = None,
    category_id: int | None = None,
    created_by: int | None = None,
    note: str | None = None,
    now: datetime | None = None,
) -> InventorySession:
    """Ouvre une session de comptage et prépare une ligne « à compter » par produit du périmètre."""
    if kind not in SESSION_KINDS:
        raise ValueError("Type de comptage inconnu.")
    if mode not in ("alone", "staff"):
        raise ValueError("Mode de comptage inconnu.")
    shop_id = _require_shop(db)
    merchant_id = get_current_merchant(db)
    if merchant_id is None:
        raise ValueError("Commerçant requis pour un comptage.")

    stocked = db.query(ShopInventory.product_id).filter(
        ShopInventory.shop_id == shop_id, ~ShopInventory.product_id.in_(service_ids(db)))
    if category_id is not None:
        stocked = stocked.join(Product, Product.id == ShopInventory.product_id).filter(
            Product.category_id == category_id
        )
    available = {row[0] for row in stocked.all()}
    if product_ids is not None:
        wanted = list(dict.fromkeys(int(pid) for pid in product_ids))
        if any(pid not in available for pid in wanted):
            raise ValueError("Produit absent du périmètre de cette boutique.")
        chosen = wanted
    else:
        chosen = sorted(available)
    if not chosen:
        raise ValueError("Aucun produit à compter.")

    session = InventorySession(
        merchant_id=merchant_id,
        shop_id=shop_id,
        kind=kind,
        status="COUNTING",
        mode=mode,
        blind=bool(blind),
        category_id=category_id,
        created_by_user_id=created_by,
        created_at=now or datetime.utcnow(),
        note=note,
    )
    db.add(session)
    db.flush()
    for product_id in chosen:
        db.add(
            InventoryLine(
                session_id=session.id,
                merchant_id=merchant_id,
                shop_id=shop_id,
                product_id=product_id,
                attempt=1,
                status="pending",
            )
        )
    db.flush()
    return session


def record_count(
    db: Session,
    session_id: int,
    product_id: int,
    counted_qty: int | None,
    *,
    counted_by: int | None = None,
    counted_at: datetime | None = None,
    status: str = "counted",
    reason: str | None = None,
) -> InventoryLine:
    """Enregistre un comptage (ou « passé » / « introuvable »). Ne touche pas au stock."""
    session = _get_session(db, session_id)
    if session.status != "COUNTING":
        raise ValueError("Cette session n'accepte plus de comptage.")
    if status not in _COUNT_STATUSES:
        raise ValueError("Statut de comptage inconnu.")
    if status == "counted":
        if counted_qty is None or int(counted_qty) < 0:
            raise ValueError("La quantité comptée doit être un entier positif ou nul.")
    when = counted_at or datetime.utcnow()

    latest = _latest_lines(db, session.id).get(int(product_id))
    if latest is None:
        raise ValueError("Ce produit n'est pas dans le périmètre de la session.")
    if latest.status == "pending":
        line = latest
    else:                          # recomptage : nouvel essai, l'historique est conservé
        line = InventoryLine(
            session_id=session.id,
            merchant_id=session.merchant_id,
            shop_id=session.shop_id,
            product_id=latest.product_id,
            attempt=latest.attempt + 1,
        )
        db.add(line)
    line.status = status
    line.counted_qty = int(counted_qty) if status == "counted" else None
    line.counted_at = when
    line.counted_by_user_id = counted_by
    line.reason = reason
    db.flush()
    return line


def _recompute(db: Session, line: InventoryLine, product: Product) -> None:
    expected = expected_stock_at(db, line.product_id, line.shop_id, line.counted_at)
    line.expected_qty = expected
    line.variance = int(line.counted_qty) - expected
    line.unit_cost = int(product.purchase_price or 0)
    line.variance_value = line.variance * line.unit_cost


def reconcile(db: Session, session_id: int, *, now: datetime | None = None) -> InventorySession:
    """Calcule attendu et écart de chaque ligne comptée. Peut être rejoué (ventes tardives)."""
    session = _get_session(db, session_id)
    if session.status not in ("COUNTING", "REVIEW"):
        raise ValueError("Cette session ne peut plus être rapprochée.")
    lines = [
        line for line in _latest_lines(db, session.id).values()
        if line.status in ("counted", "matched", "review", "approved")
    ]
    products = {
        p.id: p for p in db.query(Product).filter(Product.id.in_([l.product_id for l in lines] or [0])).all()
    }
    for line in lines:
        previous = line.variance
        _recompute(db, line, products[line.product_id])
        if line.variance == 0:
            line.status = "matched"
        elif line.status != "approved" or previous != line.variance:
            line.status = "review"
    session.status = "REVIEW"
    db.flush()
    return session


def review_line(
    db: Session,
    line_id: int,
    *,
    approve: bool,
    reviewer_id: int | None,
    reason: str | None = None,
    now: datetime | None = None,
) -> InventoryLine:
    """Approuve ou refuse l'écart d'une ligne. Un motif est obligatoire pour approuver."""
    line = db.query(InventoryLine).filter(InventoryLine.id == line_id).first()
    if line is None:
        raise ValueError("Ligne de comptage introuvable.")
    session = _get_session(db, line.session_id)
    if session.status != "REVIEW":
        raise ValueError("La session n'est pas en revue.")
    if line.status not in ("review", "approved", "rejected"):
        raise ValueError("Cette ligne n'a pas d'écart à décider.")
    if approve and not (reason or "").strip():
        raise ValueError("Un motif est obligatoire pour approuver un écart.")
    line.status = "approved" if approve else "rejected"
    line.reviewed_by_user_id = reviewer_id
    line.reviewed_at = now or datetime.utcnow()
    line.review_note = reason
    db.flush()
    return line


def apply_session(
    db: Session,
    session_id: int,
    *,
    applied_by: int | None = None,
    now: datetime | None = None,
) -> list[StockChange]:
    """Applique les écarts approuvés, en delta, une seule fois. Rejouer ne fait rien."""
    session = _get_session(db, session_id, lock=True)
    if session.status == "APPLIED":
        return []
    if session.status != "REVIEW":
        raise ValueError("La session doit être rapprochée avant d'être appliquée.")
    when = now or datetime.utcnow()

    lines = list(_latest_lines(db, session.id).values())
    if any(line.status in ("counted", "review") for line in lines):
        raise ValueError("Des lignes attendent un rapprochement ou une décision.")

    to_apply = [line for line in lines if line.status == "approved"]
    verified = [line for line in lines if line.status in ("matched", "approved")]
    products = {
        p.id: p
        for p in db.query(Product).filter(Product.id.in_([l.product_id for l in verified] or [0])).all()
    }
    lock_stock_rows(db, [products[l.product_id] for l in to_apply])

    changes: list[StockChange] = []
    for line in sorted(to_apply, key=lambda l: l.product_id):
        product = products[line.product_id]
        before = line.variance
        _recompute(db, line, product)
        if line.variance != before:
            line.status = "review"        # des ventes tardives ont changé l'écart : à revoir
            raise ValueError("L'écart a changé depuis l'approbation : à revoir.")
        change = apply_stock_movement(
            db,
            product,
            line.variance,
            movement_type=ADJUSTMENT_TYPE,
            reference_type="inventory_line",
            reference_id=line.id,
            note=(
                f"Comptage {session.kind} : attendu {line.expected_qty}, compté {line.counted_qty}"
                + (f" ({line.review_note})" if line.review_note else "")
            )[:255],
            idempotency_key=f"inventory-line-{line.id}",
            occurred_at=when,
        )
        line.adjustment_movement_id = change.movement.id if change.movement is not None else None
        line.status = "applied"
        changes.append(change)

    for line in verified:
        db.query(ShopInventory).filter(
            ShopInventory.shop_id == session.shop_id, ShopInventory.product_id == line.product_id
        ).update({ShopInventory.last_counted_at: line.counted_at}, synchronize_session=False)

    session.self_approved = any(
        line.reviewed_by_user_id is not None and line.reviewed_by_user_id == line.counted_by_user_id
        for line in to_apply
    )
    session.status = "APPLIED"
    session.applied_by_user_id = applied_by
    session.applied_at = when
    db.flush()
    return changes


def pick_daily_products(db: Session, *, size: int, today: datetime) -> list[int]:
    """Tirage du jour : plus un produit vaut cher en stock et plus il est resté longtemps
    sans comptage, plus il a de chances d'être tiré. Tirage reproductible (boutique + date)
    sans remise, pour que deux téléphones voient la même liste."""
    shop_id = _require_shop(db)
    rows = (
        db.query(ShopInventory.product_id, ShopInventory.stock, ShopInventory.last_counted_at, Product.purchase_price)
        .join(Product, Product.id == ShopInventory.product_id)
        .filter(ShopInventory.shop_id == shop_id, ~ShopInventory.product_id.in_(service_ids(db)))
        .all()
    )
    if not rows:
        return []
    values = {r[0]: max(int(r[1] or 0), 0) * int(r[3] or 0) for r in rows}
    top = max(values.values()) or 1
    rng = random.Random(f"{shop_id}-{today.date().isoformat()}")
    keyed = []
    for product_id, _stock, last, _price in rows:
        days = 60 if last is None else min((today - last).days, 60)
        weight = (1 + values[product_id] / top) * (1 + days / 10)
        keyed.append((rng.random() ** (1 / weight), product_id))
    keyed.sort(reverse=True)
    return [pid for _key, pid in keyed[: max(1, size)]]


def get_or_create_daily(
    db: Session,
    *,
    size: int = 10,
    created_by: int | None = None,
    now: datetime | None = None,
) -> InventorySession:
    """Liste du jour : une seule session « daily » ouverte par boutique et par jour."""
    shop_id = _require_shop(db)
    now = now or datetime.utcnow()
    start = datetime(now.year, now.month, now.day)
    existing = (
        db.query(InventorySession)
        .filter(
            InventorySession.shop_id == shop_id,
            InventorySession.kind == "daily",
            InventorySession.created_at >= start,
            InventorySession.created_at < start + timedelta(days=1),
        )
        .order_by(InventorySession.id.desc())
        .first()
    )
    if existing is not None:
        return existing
    picks = pick_daily_products(db, size=size, today=now)
    if not picks:
        raise ValueError("Aucun produit à compter dans cette boutique.")
    return create_session(
        db, kind="daily", mode="staff", blind=True, product_ids=picks, created_by=created_by, now=now
    )
