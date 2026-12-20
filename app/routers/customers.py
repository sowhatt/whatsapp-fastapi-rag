from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.customer import Customer
from app.models.payment import Payment
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.rbac import require_permission
from app.schemas.customer import CustomerCreate, CustomerRead

router = APIRouter(tags=["clients"])


@router.get("/customers", response_model=list[CustomerRead])
def list_customers(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("customer.read")),
):
    """Liste tous les clients."""
    return db.query(Customer).all()


@router.post("/customers", response_model=CustomerRead)
def create_customer(
    payload: CustomerCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("customer.create")),
):
    """Crée un client avec son téléphone et son encours éventuel."""
    customer = Customer(
        name=payload.name,
        phone=payload.phone,
        debt=payload.debt,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.get("/customers/debtors")
def list_customer_debtors(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("customer.read")),
):
    """Retourne uniquement les clients qui ont une dette en cours."""
    return db.query(Customer).filter(Customer.debt > 0).all()


@router.get("/customers/{customer_id}/debt")
def get_customer_debt(
    customer_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("customer.read")),
):
    """Retourne la dette totale d’un client précis."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Client introuvable")

    return {
        "customer_id": customer.id,
        "name": customer.name,
        "debt": customer.debt,
    }


def _items_summaries(db: Session, sale_ids: list[int]) -> dict[int, str]:
    """Résumé lisible des produits de chaque vente : « 3 × Pagne + 1 autre »."""
    if not sale_ids:
        return {}
    rows = (
        db.query(SaleItem.sale_id, SaleItem.quantity, Product.name)
        .join(Product, Product.id == SaleItem.product_id)
        .filter(SaleItem.sale_id.in_(sale_ids))
        .order_by(SaleItem.id)
        .all()
    )
    grouped: dict[int, list[tuple[int, str]]] = {}
    for sale_id, quantity, name in rows:
        grouped.setdefault(sale_id, []).append((quantity, name))
    summaries: dict[int, str] = {}
    for sale_id, lines in grouped.items():
        first = f"{lines[0][0]} × {lines[0][1]}"
        others = len(lines) - 1
        summaries[sale_id] = first if not others else f"{first} + {others} autre{'s' if others > 1 else ''}"
    return summaries


def _iso(value):
    return value.isoformat() if value is not None else None


@router.get("/receivables/details")
def receivable_details(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("sale.read")),
):
    """Produits vendus pour chaque créance ouverte de la boutique active (lignes de créance lisibles)."""
    from app.routers.sales import _sales_query

    sales = (
        _sales_query(db)
        .filter(Sale.remaining_amount > 0, Sale.status != "cancelled", Sale.customer_id.isnot(None))
        .all()
    )
    summaries = _items_summaries(db, [sale.id for sale in sales])
    return [{"sale_id": sale.id, "items_summary": summaries.get(sale.id)} for sale in sales]


@router.get("/customers/{customer_id}/statement")
def customer_statement(
    customer_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("customer.read")),
    _sales_allowed: None = Depends(require_permission("sale.read")),
):
    """Relevé de compte d'un client : ses ventes de la boutique active, ce qu'il a payé et ce qu'il reste à payer."""
    from app.routers.sales import _sales_query

    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Client introuvable")

    sales = (
        _sales_query(db)
        .filter(Sale.customer_id == customer_id, Sale.status != "cancelled")
        .order_by(Sale.created_at.desc(), Sale.id.desc())
        .all()
    )
    sale_ids = [sale.id for sale in sales]
    summaries = _items_summaries(db, sale_ids)
    payments_by_sale: dict[int, list[Payment]] = {}
    if sale_ids:
        for payment in (
            db.query(Payment)
            .filter(Payment.sale_id.in_(sale_ids))
            .order_by(Payment.paid_at.asc(), Payment.id.asc())
            .all()
        ):
            payments_by_sale.setdefault(payment.sale_id, []).append(payment)

    return {
        "customer": {"id": customer.id, "name": customer.name, "phone": customer.phone, "debt": customer.debt},
        "totals": {
            "sold": sum(int(sale.total_amount or 0) for sale in sales),
            "paid": sum(int(sale.paid_amount or 0) for sale in sales),
            "remaining": sum(int(sale.remaining_amount or 0) for sale in sales),
        },
        "sales": [
            {
                "id": sale.id,
                "sale_number": sale.sale_number if sale.sale_number is not None else sale.id,
                "created_at": _iso(sale.created_at),
                "due_date": _iso(sale.due_date),
                "total_amount": int(sale.total_amount or 0),
                "paid_amount": int(sale.paid_amount or 0),
                "remaining_amount": int(sale.remaining_amount or 0),
                "status": sale.status,
                "currency_code": getattr(sale, "currency_code", None),
                "items_summary": summaries.get(sale.id),
                "payments": [
                    {
                        "amount": int(payment.amount or 0),
                        "channel": payment.channel,
                        "reference": payment.reference,
                        "paid_at": _iso(payment.effective_at or payment.paid_at),
                    }
                    for payment in payments_by_sale.get(sale.id, [])
                ],
            }
            for sale in sales
        ],
    }
