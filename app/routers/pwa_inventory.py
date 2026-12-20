"""Comptage d'inventaire (PWA) — T3.

Droits : `stock.count` pour compter, `stock.adjust` pour valider et appliquer un écart.
En comptage « à l'aveugle », celui qui compte et n'a pas `stock.adjust` ne voit ni le stock
attendu ni l'écart. Rien ici n'écrit le stock directement : tout passe par le service.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.inventory_count import InventoryLine, InventorySession
from app.models.product import Product
from app.models.product_barcode import ProductBarcode
from app.models.shop_inventory import ShopInventory
from app.rbac import current_has_permission, require_permission
from app.services import inventory_count as ic
from app.services.shop_context_service import get_current_shop_id, get_current_user_id

router = APIRouter(prefix="/inventory", tags=["PWA inventaire"])


class SessionCreate(BaseModel):
    kind: str = Field(pattern="^(baseline|partial|full)$")
    mode: str = Field(default="staff", pattern="^(alone|staff)$")
    blind: bool = True
    product_ids: list[int] | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    note: str | None = Field(default=None, max_length=500)


class CountPayload(BaseModel):
    product_id: int
    counted_qty: int | None = Field(default=None, ge=0, le=10_000_000)
    status: str = Field(default="counted", pattern="^(counted|skipped|not_found)$")
    reason: str | None = Field(default=None, max_length=500)
    counted_at: datetime | None = None


class ReviewPayload(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=500)


def _shop(db: Session) -> int:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(status_code=409, detail="Sélectionne d'abord une boutique.")
    return shop_id


@router.get("/barcode/{barcode}")
def lookup_barcode(
    barcode: str,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    """Retrouve un produit de la boutique active à partir de son code-barres.

    Ne renvoie jamais de stock ni de prix : le comptage à l'aveugle reste intact.
    """
    shop_id = _shop(db)
    merchant_id = get_current_merchant(db)
    code = "".join(ch for ch in str(barcode or "") if ch.isdigit())
    if len(code) < 8 or len(code) > 14:
        raise HTTPException(status_code=422, detail="Code-barres invalide.")
    query = (
        db.query(Product)
        .join(ProductBarcode, (ProductBarcode.product_id == Product.id) & (ProductBarcode.barcode == code))
        .join(ShopInventory, (ShopInventory.product_id == Product.id) & (ShopInventory.shop_id == shop_id))
    )
    if merchant_id is not None:
        query = query.filter(
            ProductBarcode.merchant_id == merchant_id,
            Product.merchant_id == merchant_id,
            ShopInventory.merchant_id == merchant_id,
        )
    product = query.first()
    if product is None:
        raise HTTPException(status_code=404, detail="Ce code-barres n'est associé à aucun produit de la boutique.")
    return {"product_id": product.id, "name": product.name, "barcode": code}


def _call(db: Session, fn, *args, **kwargs):
    """Exécute une opération de service ; toute erreur annule la transaction entière."""
    try:
        result = fn(*args, **kwargs)
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))


def _serialize(db: Session, session: InventorySession) -> dict:
    sees_numbers = (not session.blind) or current_has_permission(db, "stock.adjust")
    lines = ic._latest_lines(db, session.id)
    names = {
        p.id: p
        for p in db.query(Product).filter(Product.id.in_(list(lines) or [0])).all()
    }
    out = []
    for product_id, line in sorted(lines.items(), key=lambda kv: (names[kv[0]].name or "").lower()):
        product = names[product_id]
        row = {
            "id": line.id, "product_id": product_id, "name": product.name, "unit": product.unit,
            "status": line.status, "attempt": line.attempt,
            "counted_qty": line.counted_qty, "counted_at": line.counted_at, "reason": line.reason,
            "review_note": line.review_note,
        }
        if sees_numbers:
            row.update(
                expected_qty=line.expected_qty, variance=line.variance, variance_value=line.variance_value
            )
        out.append(row)
    summary = {"total": len(out)}
    for row in out:
        summary[row["status"]] = summary.get(row["status"], 0) + 1
    return {
        "id": session.id, "kind": session.kind, "status": session.status, "mode": session.mode,
        "blind": session.blind, "created_at": session.created_at, "applied_at": session.applied_at,
        "self_approved": session.self_approved, "note": session.note,
        "can_see_numbers": sees_numbers, "summary": summary, "lines": out,
    }


@router.post("/daily")
def daily_list(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    """Liste du jour : créée au premier appel de la journée, identique ensuite."""
    _shop(db)
    session = _call(db, ic.get_or_create_daily, db, created_by=get_current_user_id(db))
    return _serialize(db, session)


@router.get("/sessions")
def list_sessions(
    limit: int = 20,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    shop_id = _shop(db)
    rows = (
        db.query(InventorySession)
        .filter(InventorySession.shop_id == shop_id)
        .order_by(InventorySession.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return [
        {"id": s.id, "kind": s.kind, "status": s.status, "created_at": s.created_at, "applied_at": s.applied_at}
        for s in rows
    ]


@router.post("/sessions")
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.adjust")),
):
    _shop(db)
    session = _call(
        db, ic.create_session, db,
        kind=payload.kind, mode=payload.mode, blind=payload.blind,
        product_ids=payload.product_ids, category_id=payload.category_id,
        created_by=get_current_user_id(db), note=payload.note,
    )
    return _serialize(db, session)


@router.get("/sessions/{session_id}")
def get_session(
    session_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    _shop(db)
    try:
        session = ic._get_session(db, session_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return _serialize(db, session)


@router.post("/sessions/{session_id}/count")
def count_product(
    session_id: int,
    payload: CountPayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    _shop(db)
    _call(
        db, ic.record_count, db, session_id, payload.product_id, payload.counted_qty,
        counted_by=get_current_user_id(db), counted_at=payload.counted_at,
        status=payload.status, reason=payload.reason,
    )
    return _serialize(db, ic._get_session(db, session_id))


@router.post("/sessions/{session_id}/reconcile")
def reconcile_session(
    session_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.count")),
):
    """Termine le comptage : calcule les écarts. Rejouable (ventes synchronisées tard)."""
    _shop(db)
    _call(db, ic.reconcile, db, session_id)
    return _serialize(db, ic._get_session(db, session_id))


@router.post("/lines/{line_id}/review")
def review_line(
    line_id: int,
    payload: ReviewPayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.adjust")),
):
    _shop(db)
    line = _call(
        db, ic.review_line, db, line_id,
        approve=payload.approve, reviewer_id=get_current_user_id(db), reason=payload.reason,
    )
    return _serialize(db, ic._get_session(db, line.session_id))


@router.post("/sessions/{session_id}/apply")
def apply_session(
    session_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.adjust")),
):
    _shop(db)
    changes = _call(db, ic.apply_session, db, session_id, applied_by=get_current_user_id(db))
    body = _serialize(db, ic._get_session(db, session_id))
    body["adjustments_applied"] = len(changes)
    return body
