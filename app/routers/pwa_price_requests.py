"""Demandes de prix : le vendeur demande, le gérant ou le propriétaire valide."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.merchant_user import MerchantUser
from app.models.price_request import PriceRequest
from app.models.product import Product
from app.rbac import current_has_permission, is_owner_or_internal, require_permission
from app.services import push as push_service
from app.services.price_requests import APPROVED_TTL, PENDING_TTL, effective_status, now
from app.services.shop_context_service import get_current_shop_id

router = APIRouter(prefix="/price-requests", tags=["PWA demandes de prix"])

RECENT = timedelta(hours=24)
MAX_ROWS = 100


class RequestPayload(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=100000)
    requested_price: int = Field(gt=0, le=1_000_000_000)
    reason: str = Field(min_length=1, max_length=160)


class DecisionPayload(BaseModel):
    note: str | None = Field(default=None, max_length=160)


def _user_id(db: Session) -> int:
    user_id = db.info.get("pwa_user_id")
    if user_id is None:
        raise HTTPException(status_code=403, detail="Cette action demande un compte employé.")
    return user_id


def _scope(db: Session):
    return (
        db.query(PriceRequest)
        .filter(PriceRequest.merchant_id == get_current_merchant(db))
        .filter(
            (PriceRequest.shop_id == get_current_shop_id(db)) | (PriceRequest.shop_id.is_(None))
        )
    )


def _serialize(db, req: PriceRequest, names: dict, products: dict, show_cost: bool) -> dict:
    product = products.get(req.product_id)
    data = {
        "id": req.id,
        "product_id": req.product_id,
        "product": product.name if product else "Produit supprimé",
        "quantity": req.quantity,
        "catalog_price": req.catalog_price,
        "requested_price": req.requested_price,
        "reason": req.reason,
        "status": effective_status(req),
        "requested_by": names.get(req.requested_by_user_id, "Non renseigné"),
        "requested_by_id": req.requested_by_user_id,
        "decided_by": names.get(req.decided_by_user_id) if req.decided_by_user_id else None,
        "decision_note": req.decision_note,
        "expires_at": req.expires_at.isoformat(),
        "created_at": req.created_at.isoformat(),
    }
    if show_cost:
        data["below_cost"] = bool(product and req.requested_price < int(product.purchase_price or 0))
    return data


def _load(db: Session, rows: list[PriceRequest], show_cost: bool) -> list[dict]:
    ids = {r.requested_by_user_id for r in rows} | {r.decided_by_user_id for r in rows if r.decided_by_user_id}
    names = {}
    if ids:
        names = {
            u.id: u.full_name
            for u in db.query(MerchantUser).filter(MerchantUser.id.in_(ids)).all()
        }
    products = {}
    pids = {r.product_id for r in rows}
    if pids:
        products = {p.id: p for p in db.query(Product).filter(Product.id.in_(pids)).all()}
    return [_serialize(db, r, names, products, show_cost) for r in rows]


@router.post("", status_code=201)
def create_request(
    payload: RequestPayload,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.create")),
):
    user_id = _user_id(db)
    if current_has_permission(db, "sale.price_override"):
        raise HTTPException(
            status_code=400,
            detail="Ton rôle permet de changer le prix directement, sans demande.",
        )
    product = db.query(Product).filter(Product.id == payload.product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    catalog = int(product.price or 0)
    if payload.requested_price == catalog:
        raise HTTPException(status_code=400, detail="Ce prix est déjà le prix catalogue.")
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Indique le motif de la demande.")

    existing = (
        _scope(db)
        .filter(
            PriceRequest.requested_by_user_id == user_id,
            PriceRequest.product_id == product.id,
            PriceRequest.requested_price == payload.requested_price,
            PriceRequest.quantity == payload.quantity,
            PriceRequest.status == "pending",
            PriceRequest.expires_at > now(),
        )
        .first()
    )
    if existing is not None:
        return _load(db, [existing], False)[0]

    created = now()
    req = PriceRequest(
        merchant_id=get_current_merchant(db),
        shop_id=get_current_shop_id(db),
        product_id=product.id,
        requested_by_user_id=user_id,
        quantity=payload.quantity,
        catalog_price=catalog,
        requested_price=payload.requested_price,
        reason=reason,
        status="pending",
        created_at=created,
        expires_at=created + PENDING_TTL,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    result = _load(db, [req], False)[0]
    push_service.notify_deciders(
        db, req.merchant_id,
        {
            "title": "Demande de prix",
            "body": f"{result['requested_by']} : {result['product']} à {req.requested_price} F (catalogue {catalog} F)",
            "url": "/auth/app?open=priceRequests",
            "tab": "priceRequests",
            "tag": f"price-request-{req.id}",
        },
        exclude_user_id=user_id,
    )
    return result


@router.get("")
def list_requests(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.create")),
):
    """Gérant/propriétaire : demandes en attente + décisions des dernières 24 h.
    Vendeur : ses propres demandes des dernières 24 h."""
    decider = current_has_permission(db, "sale.price_override")
    query = _scope(db).filter(PriceRequest.created_at >= now() - RECENT)
    if not decider:
        query = query.filter(PriceRequest.requested_by_user_id == db.info.get("pwa_user_id"))
    rows = query.order_by(PriceRequest.id.desc()).limit(MAX_ROWS).all()
    items = _load(db, rows, decider)
    pending = [i for i in items if i["status"] == "pending"]
    return {
        "can_decide": decider,
        "pending_count": len(pending),
        "items": sorted(items, key=lambda i: (i["status"] != "pending", -i["id"])),
    }


def _get_pending(db: Session, request_id: int) -> PriceRequest:
    req = _scope(db).filter(PriceRequest.id == request_id).with_for_update().first()
    if req is None:
        raise HTTPException(status_code=404, detail="Demande introuvable")
    status = effective_status(req)
    if status != "pending":
        labels = {
            "approved": "déjà acceptée", "rejected": "déjà refusée", "used": "déjà utilisée",
            "cancelled": "annulée", "expired": "expirée",
        }
        raise HTTPException(status_code=409, detail=f"Cette demande est {labels.get(status, status)}.")
    return req


@router.post("/{request_id}/approve")
def approve(
    request_id: int,
    payload: DecisionPayload | None = None,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.price_override")),
):
    req = _get_pending(db, request_id)
    product = db.query(Product).filter(Product.id == req.product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    if req.requested_price < int(product.purchase_price or 0) and not is_owner_or_internal(db):
        raise HTTPException(
            status_code=403,
            detail="Prix sous le coût d'achat : seul le propriétaire peut le valider.",
        )
    decided = now()
    req.status = "approved"
    req.decided_by_user_id = db.info.get("pwa_user_id")
    req.decided_at = decided
    req.decision_note = (payload.note.strip() if payload and payload.note else None) or None
    req.expires_at = decided + APPROVED_TTL
    db.commit()
    return _load(db, [req], True)[0]


@router.post("/{request_id}/reject")
def reject(
    request_id: int,
    payload: DecisionPayload | None = None,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.price_override")),
):
    req = _get_pending(db, request_id)
    req.status = "rejected"
    req.decided_by_user_id = db.info.get("pwa_user_id")
    req.decided_at = now()
    req.decision_note = (payload.note.strip() if payload and payload.note else None) or None
    db.commit()
    return _load(db, [req], True)[0]


@router.post("/{request_id}/cancel")
def cancel(
    request_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.create")),
):
    req = _get_pending(db, request_id)
    if req.requested_by_user_id != db.info.get("pwa_user_id"):
        raise HTTPException(status_code=403, detail="Tu ne peux annuler que tes propres demandes.")
    req.status = "cancelled"
    db.commit()
    return _load(db, [req], False)[0]
