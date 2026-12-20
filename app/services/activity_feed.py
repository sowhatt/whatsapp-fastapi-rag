"""Journal d'activité (PWA) : ventes, achats, dépenses, annulations, comptages.

Lecture seule : rien ici n'écrit en base. Les opérations sont rattachées à la boutique et à
leur auteur par `ShopOperation` (ventes, achats, dépenses) et par les tables d'annulation
(`actor_user_id`). Sans le droit `report.read`, on ne voit que ses propres opérations.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.customer_refund import SaleCancellation
from app.models.financial_entry import FinancialEntry
from app.models.inventory_count import InventorySession
from app.models.merchant_user import MerchantUser
from app.models.purchase import Purchase, PurchaseCancellation
from app.models.sale import Sale
from app.models.shop_operation import ShopOperation
from app.models.supplier import Supplier

KINDS = ("sale", "purchase", "expense", "cancellation", "inventory")

_INVENTORY_LABEL = {
    "baseline": "Comptage de départ",
    "daily": "Comptage du jour",
    "partial": "Comptage partiel",
    "full": "Inventaire complet",
}
_INVENTORY_STATUS = {
    "DRAFT": "brouillon", "COUNTING": "en cours", "REVIEW": "à valider",
    "APPROVED": "validé", "APPLIED": "écarts appliqués", "CLOSED": "terminé",
    "REJECTED": "refusé", "CANCELLED": "annulé",
}


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds") + "Z"


def build_feed(
    db: Session,
    *,
    shop_id: int,
    only_user_id: int | None,
    kinds: set[str] | None = None,
    limit: int = 30,
    before: datetime | None = None,
) -> list[dict]:
    """Opérations récentes, de la plus récente à la plus ancienne.

    `only_user_id` : si renseigné, seules les opérations de cette personne sont renvoyées.
    `before` (UTC naïf) : ne renvoie que ce qui est strictement plus ancien (pagination).
    """
    wanted = set(KINDS) if not kinds else (set(kinds) & set(KINDS))
    items: list[dict] = []
    user_ids: set[int] = set()

    def joined(model, entity_type: str, *extra):
        q = (
            db.query(model, ShopOperation)
            .join(
                ShopOperation,
                (ShopOperation.entity_type == entity_type) & (ShopOperation.entity_id == model.id),
            )
            .filter(ShopOperation.shop_id == shop_id, *extra)
        )
        if only_user_id is not None:
            q = q.filter(ShopOperation.user_id == only_user_id)
        if before is not None:
            q = q.filter(model.created_at < before)
        return q.order_by(model.created_at.desc(), model.id.desc()).limit(limit).all()

    if "sale" in wanted:
        rows = joined(Sale, "sale")
        customers = {c.id: c.name for c in db.query(Customer).filter(
            Customer.id.in_({s.customer_id for s, _ in rows if s.customer_id})).all()} if rows else {}
        for s, op in rows:
            user_ids.add(op.user_id or 0)
            number = f"n° {s.sale_number}" if s.sale_number else f"#{s.id}"
            items.append({
                "kind": "sale", "id": s.id, "at": _naive_utc(s.created_at),
                "title": f"Vente {number}",
                "detail": customers.get(s.customer_id) or "Client de passage",
                "amount": int(s.total_amount or 0), "sign": 1,
                "status": s.status, "user_id": op.user_id,
            })

    if "purchase" in wanted:
        rows = joined(Purchase, "purchase")
        suppliers = {x.id: x.name for x in db.query(Supplier).filter(
            Supplier.id.in_({p.supplier_id for p, _ in rows if p.supplier_id})).all()} if rows else {}
        for p, op in rows:
            user_ids.add(op.user_id or 0)
            items.append({
                "kind": "purchase", "id": p.id, "at": _naive_utc(p.created_at),
                "title": f"Achat #{p.id}",
                "detail": suppliers.get(p.supplier_id) or "Fournisseur non précisé",
                "amount": int(p.total_amount or 0), "sign": -1,
                "status": p.status, "user_id": op.user_id,
            })

    if "expense" in wanted:
        rows = joined(
            FinancialEntry, "financial_entry",
            FinancialEntry.entry_type == "expense", FinancialEntry.origin_kind == "manual",
        )
        for e, op in rows:
            user_ids.add(op.user_id or 0)
            items.append({
                "kind": "expense", "id": e.id, "at": _naive_utc(e.created_at),
                "title": "Dépense", "detail": e.label,
                "amount": int(e.amount or 0), "sign": -1,
                "status": None, "user_id": op.user_id,
            })

    if "cancellation" in wanted:
        sq = db.query(SaleCancellation).filter(SaleCancellation.shop_id == shop_id)
        pq = db.query(PurchaseCancellation).filter(PurchaseCancellation.shop_id == shop_id)
        if only_user_id is not None:
            sq = sq.filter(SaleCancellation.actor_user_id == only_user_id)
            pq = pq.filter(PurchaseCancellation.actor_user_id == only_user_id)
        if before is not None:
            before_utc = before.replace(tzinfo=timezone.utc)
            sq = sq.filter(SaleCancellation.cancelled_at < before_utc)
            pq = pq.filter(PurchaseCancellation.cancelled_at < before_utc)
        sales_c = sq.order_by(SaleCancellation.cancelled_at.desc()).limit(limit).all()
        sale_nums = {s.id: s.sale_number for s in db.query(Sale).filter(
            Sale.id.in_([c.sale_id for c in sales_c])).all()} if sales_c else {}
        for c in sales_c:
            at = _naive_utc(c.cancelled_at)
            user_ids.add(c.actor_user_id or 0)
            number = f"n° {sale_nums[c.sale_id]}" if sale_nums.get(c.sale_id) else f"#{c.sale_id}"
            items.append({
                "kind": "cancellation", "id": c.sale_id, "at": at,
                "title": f"Vente {number} annulée", "detail": c.reason or "",
                "amount": None, "sign": 0, "status": "cancelled", "user_id": c.actor_user_id,
            })
        for c in pq.order_by(PurchaseCancellation.cancelled_at.desc()).limit(limit).all():
            at = _naive_utc(c.cancelled_at)
            user_ids.add(c.actor_user_id or 0)
            items.append({
                "kind": "cancellation", "id": c.purchase_id, "at": at,
                "title": f"Achat #{c.purchase_id} annulé", "detail": c.reason or "",
                "amount": None, "sign": 0, "status": "cancelled", "user_id": c.actor_user_id,
            })

    if "inventory" in wanted:
        q = db.query(InventorySession).filter(InventorySession.shop_id == shop_id)
        if only_user_id is not None:
            q = q.filter(InventorySession.created_by_user_id == only_user_id)
        if before is not None:
            q = q.filter(InventorySession.created_at < before)
        for s in q.order_by(InventorySession.created_at.desc()).limit(limit).all():
            user_ids.add(s.created_by_user_id or 0)
            items.append({
                "kind": "inventory", "id": s.id, "at": _naive_utc(s.created_at),
                "title": _INVENTORY_LABEL.get(s.kind, "Comptage"),
                "detail": _INVENTORY_STATUS.get(s.status, s.status.lower())
                + (" · validé par la personne qui a compté" if s.self_approved else ""),
                "amount": None, "sign": 0, "status": s.status, "user_id": s.created_by_user_id,
            })

    names = {}
    real_ids = {i for i in user_ids if i}
    if real_ids:
        names = {u.id: u.full_name for u in db.query(MerchantUser).filter(MerchantUser.id.in_(real_ids)).all()}

    items = [i for i in items if i["at"] is not None]
    items.sort(key=lambda i: (i["at"], i["id"]), reverse=True)
    out = []
    for i in items[:limit]:
        out.append({**i, "at": _iso(i["at"]), "user_name": names.get(i["user_id"])})
    return out
