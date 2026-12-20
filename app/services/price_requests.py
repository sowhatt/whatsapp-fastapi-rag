"""Demandes de prix : règles de validité, partagées par la route et la vente."""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.price_request import PriceRequest

PENDING_TTL = timedelta(hours=2)    # une demande sans réponse s'éteint
APPROVED_TTL = timedelta(minutes=30)  # un accord se consomme vite


def now() -> datetime:
    return datetime.utcnow()


def effective_status(req: PriceRequest) -> str:
    if req.status in ("pending", "approved") and req.expires_at <= now():
        return "expired"
    return req.status


def consume_for_sale(
    db: Session, request_id: int, user_id: int | None, product_id: int,
    product_name: str, quantity: int, unit_price: int,
) -> PriceRequest:
    """Vérifie l'accord et le verrouille (usage unique) ; le marquage « utilisé » suit la vente."""
    req = (
        db.query(PriceRequest)
        .filter(PriceRequest.id == request_id)
        .with_for_update()
        .first()
    )
    merchant_id = db.info.get("merchant_id")
    if (
        req is None
        or (merchant_id is not None and req.merchant_id != merchant_id)
        or user_id is None
        or req.requested_by_user_id != user_id
    ):
        raise HTTPException(status_code=403, detail=f"Accord de prix introuvable pour {product_name}")
    status = effective_status(req)
    if status != "approved":
        wording = {
            "pending": "n'est pas encore validé",
            "used": "a déjà servi",
            "expired": "a expiré, refais une demande",
            "rejected": "a été refusé",
            "cancelled": "a été annulé",
        }.get(status, "n'est pas valable")
        raise HTTPException(status_code=403, detail=f"L'accord de prix pour {product_name} {wording}")
    if (
        req.product_id != product_id
        or req.requested_price != unit_price
        or quantity > req.quantity
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                f"L'accord vaut pour {req.quantity} × {req.requested_price} F "
                f"sur ce produit seulement ({product_name})"
            ),
        )
    return req
