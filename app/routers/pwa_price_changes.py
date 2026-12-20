"""Prix modifiés à la vente : qui a vendu à un autre prix que le catalogue, et pourquoi."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.merchant_user import MerchantUser
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.rbac import require_permission

router = APIRouter(prefix="/price-changes", tags=["PWA prix modifiés"])

MAX_ROWS = 200


@router.get("")
def list_price_changes(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("report.read")),
):
    since = datetime.utcnow() - timedelta(days=days)
    rows = (
        db.query(SaleItem, Sale, Product, MerchantUser)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .outerjoin(
            MerchantUser,
            (MerchantUser.id == SaleItem.price_changed_by_user_id)
            & (MerchantUser.merchant_id == Sale.merchant_id),
        )
        .filter(
            Sale.created_at >= since,
            Sale.status != "cancelled",
            SaleItem.catalog_price_snapshot.isnot(None),
            SaleItem.unit_price != SaleItem.catalog_price_snapshot,
        )
        .order_by(Sale.created_at.desc(), SaleItem.id.desc())
        .all()
    )

    items = []
    by_user: dict[str, dict] = {}
    total_discount = 0
    total_increase = 0
    below_cost_count = 0
    for item, sale, product, user in rows:
        catalog = int(item.catalog_price_snapshot or 0)
        applied = int(item.unit_price or 0)
        quantity = int(item.quantity or 0)
        gap = (applied - catalog) * quantity  # négatif = rabais
        below_cost = applied < int(item.unit_cost_snapshot or 0)
        if gap < 0:
            total_discount += -gap
        else:
            total_increase += gap
        if below_cost:
            below_cost_count += 1
        author = user.full_name if user is not None else "Non renseigné"
        approver = None
        if item.price_approved_by_user_id:
            approver_row = db.query(MerchantUser).filter(
                MerchantUser.id == item.price_approved_by_user_id
            ).first()
            approver = approver_row.full_name if approver_row else None
        bucket = by_user.setdefault(
            author, {"author": author, "count": 0, "discount": 0, "increase": 0}
        )
        bucket["count"] += 1
        if gap < 0:
            bucket["discount"] += -gap
        else:
            bucket["increase"] += gap
        items.append(
            {
                "sale_id": sale.id,
                "sale_number": sale.reference_number,
                "created_at": sale.created_at.isoformat() if sale.created_at else None,
                "product": product.name,
                "quantity": quantity,
                "catalog_price": catalog,
                "applied_price": applied,
                "gap": gap,
                "below_cost": below_cost,
                "author": author,
                "reason": item.price_change_reason,
                "approved_by": approver,
            }
        )

    return {
        "days": days,
        "count": len(items),
        "total_discount": total_discount,
        "total_increase": total_increase,
        "below_cost_count": below_cost_count,
        "by_user": sorted(by_user.values(), key=lambda b: -b["discount"]),
        "items": items[:MAX_ROWS],
        "truncated": len(items) > MAX_ROWS,
    }
