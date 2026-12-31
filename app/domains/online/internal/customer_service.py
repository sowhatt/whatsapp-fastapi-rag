"""Clients d'une boutique, déduits de ses commandes en ligne : une personne = un numéro de téléphone.

Un client est désigné par l'une de ses commandes, jamais par son numéro : celui-ci ne passe pas dans une adresse.
"""
from __future__ import annotations

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.domains.online.internal.order_models import OnlineOrder


def _summary_query(*, merchant_id: int, db: Session):
    kept = case((OnlineOrder.status != "cancelled", 1), else_=0)
    return db.query(
        OnlineOrder.customer_phone, func.max(OnlineOrder.id), func.sum(kept),
        func.sum(kept * OnlineOrder.total_amount), func.max(OnlineOrder.created_at),
    ).filter(OnlineOrder.merchant_id == merchant_id).group_by(OnlineOrder.customer_phone)


def _rows(rows, *, merchant_id: int, db: Session) -> list[dict]:
    # Le nom affiché est celui de la commande la plus récente.
    names = dict(db.query(OnlineOrder.id, OnlineOrder.customer_name).filter(
        OnlineOrder.merchant_id == merchant_id, OnlineOrder.id.in_([row[1] for row in rows])).all())
    return [{"id": latest, "name": names.get(latest) or phone, "phone": phone, "orders_count": int(count or 0),
             "total": int(total or 0), "last_order_at": last} for phone, latest, count, total, last in rows]


def list_customers(*, merchant_id: int, db: Session, limit: int = 300) -> list[dict]:
    rows = (_summary_query(merchant_id=merchant_id, db=db)
            .order_by(func.max(OnlineOrder.created_at).desc(), func.max(OnlineOrder.id).desc()).limit(limit).all())
    return _rows(rows, merchant_id=merchant_id, db=db)


def get_customer(*, merchant_id: int, order_id: int, db: Session) -> dict | None:
    phone = db.query(OnlineOrder.customer_phone).filter(
        OnlineOrder.merchant_id == merchant_id, OnlineOrder.id == order_id).scalar()
    if phone is None:
        return None
    rows = _summary_query(merchant_id=merchant_id, db=db).filter(OnlineOrder.customer_phone == phone).all()
    return _rows(rows, merchant_id=merchant_id, db=db)[0]
