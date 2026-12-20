from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.rbac import current_has_permission, require_permission
from app.services.inventory_intelligence_service import (
    get_inventory_intelligence,
    summarize_inventory_intelligence,
)
from app.services.stock_360_service import (
    get_stock_360,
)
from app.services.stock_history_service import get_stock_history
from app.services.shop_context_service import (
    get_current_shop_id,
)


router = APIRouter(
    prefix="/stock",
    tags=["pwa-stock-intelligence"],
)


class StockIntelligenceItem(BaseModel):
    product_id: int
    product_name: str
    unit: str | None

    stock: int
    threshold: int

    # Coûts et marges : None pour un rôle sans droit « bilan » (report.read).
    purchase_price: int | None
    price: int
    stock_value: int | None

    sold_7d: int
    sold_30d: int
    sold_90d: int

    revenue_30d: int
    cogs_30d: int | None
    gross_margin_30d: int | None

    velocity_30d: float
    days_of_cover: float | None
    rotation_proxy_30d: float | None

    last_sale_at: datetime | None
    days_since_last_sale: int | None

    target_stock: int
    recommended_quantity: int

    status: str
    traffic_light: str = "green"
    created_at: datetime | None = None


class StockIntelligenceSummary(BaseModel):
    total_products: int
    out_of_stock: int
    replenish: int
    fast: int
    normal: int
    slow: int
    dormant: int
    new: int = 0
    stock_value: int | None
    recommended_units: int


class Stock360ItemRead(BaseModel):
    product_id: int
    product_name: str
    unit: str | None

    initial_stock: int
    initial_stock_source: str

    purchase_in: int
    restock_in: int
    other_entries: int

    sale_out: int
    other_exits: int

    adjustments: int
    net_movements: int

    current_stock: int
    threshold: int

    sold_30d: int
    days_of_cover: float | None
    status: str
    traffic_light: str

    purchase_price: int | None
    price: int

    cost_value: int | None
    retail_value: int
    potential_margin: int | None

    target_stock: int
    recommended_quantity: int

    sale_cancellations: int = 0
    purchase_cancellations: int = 0
    unexplained_gap: int = 0
    created_at: datetime | None = None


class Stock360SummaryRead(BaseModel):
    total_products: int
    green: int
    orange: int
    red: int
    over: int = 0

    total_units: int

    cost_value: int | None
    retail_value: int
    potential_margin: int | None

    # Produits en stock sans prix d'achat : la marge potentielle est surestimée.
    missing_cost_count: int = 0
    gap_count: int = 0


class Stock360Response(BaseModel):
    costs_visible: bool = True
    summary: Stock360SummaryRead
    items: list[Stock360ItemRead]


class StockIntelligenceResponse(BaseModel):
    costs_visible: bool = True
    period_days: int
    target_cover_days: int
    safety_days: int
    summary: StockIntelligenceSummary
    items: list[StockIntelligenceItem]


@router.get(
    "/intelligence",
    response_model=StockIntelligenceResponse,
)
def stock_intelligence(
    target_cover_days: int = Query(
        default=30,
        ge=1,
        le=180,
    ),
    safety_days: int = Query(
        default=7,
        ge=0,
        le=90,
    ),
    db: Session = Depends(get_db),
    _allowed: None = Depends(
        require_permission("stock.read")
    ),
):
    merchant_id = get_current_merchant(db)
    shop_id = get_current_shop_id(db)

    if merchant_id is None:
        raise HTTPException(
            status_code=401,
            detail="Commerce non résolu.",
        )

    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne d'abord une boutique.",
        )

    metrics = get_inventory_intelligence(
        merchant_id=int(merchant_id),
        shop_id=int(shop_id),
        db=db,
        target_cover_days=target_cover_days,
        safety_days=safety_days,
    )

    summary = summarize_inventory_intelligence(
        metrics
    )

    costs_visible = current_has_permission(db, "report.read")
    rows = [item.__dict__.copy() for item in metrics]

    if not costs_visible:
        summary["stock_value"] = None
        for row in rows:
            row["purchase_price"] = None
            row["stock_value"] = None
            row["cogs_30d"] = None
            row["gross_margin_30d"] = None

    return StockIntelligenceResponse(
        costs_visible=costs_visible,
        period_days=30,
        target_cover_days=target_cover_days,
        safety_days=safety_days,
        summary=StockIntelligenceSummary(**summary),
        items=[StockIntelligenceItem(**row) for row in rows],
    )


@router.get(
    "/360",
    response_model=Stock360Response,
)
def stock_360(
    target_cover_days: int = Query(
        default=30,
        ge=1,
        le=180,
    ),
    safety_days: int = Query(
        default=7,
        ge=0,
        le=90,
    ),
    db: Session = Depends(get_db),
    _allowed: None = Depends(
        require_permission("stock.read")
    ),
):
    merchant_id = get_current_merchant(db)
    shop_id = get_current_shop_id(db)

    if merchant_id is None:
        raise HTTPException(
            status_code=401,
            detail="Commerce non résolu.",
        )

    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne d'abord une boutique.",
        )

    items = get_stock_360(
        merchant_id=int(merchant_id),
        shop_id=int(shop_id),
        db=db,
        target_cover_days=target_cover_days,
        safety_days=safety_days,
    )

    summary = {
        "total_products": len(items),
        "green": sum(
            1
            for item in items
            if item.traffic_light == "green"
        ),
        "orange": sum(
            1
            for item in items
            if item.traffic_light == "orange"
        ),
        "red": sum(
            1
            for item in items
            if item.traffic_light == "red"
        ),
        "over": sum(
            1
            for item in items
            if item.traffic_light == "purple"
        ),
        "total_units": sum(
            item.current_stock
            for item in items
        ),
        "cost_value": sum(
            item.cost_value
            for item in items
        ),
        "retail_value": sum(
            item.retail_value
            for item in items
        ),
        "potential_margin": sum(
            item.potential_margin
            for item in items
        ),
        "missing_cost_count": sum(
            1
            for item in items
            if item.current_stock > 0 and item.purchase_price <= 0
        ),
        "gap_count": sum(
            1
            for item in items
            if item.unexplained_gap != 0
        ),
    }

    costs_visible = current_has_permission(db, "report.read")
    rows = [item.__dict__.copy() for item in items]

    if not costs_visible:
        summary["cost_value"] = None
        summary["potential_margin"] = None
        for row in rows:
            row["purchase_price"] = None
            row["cost_value"] = None
            row["potential_margin"] = None

    return Stock360Response(
        costs_visible=costs_visible,
        summary=Stock360SummaryRead(
            **summary
        ),
        items=[Stock360ItemRead(**row) for row in rows],
    )


class StockHistoryLineRead(BaseModel):
    id: int
    created_at: datetime | None
    movement_type: str
    label: str
    quantity: int
    reference_type: str
    reference_id: int
    reference_label: str | None
    note: str | None
    balance_after: int


class StockHistoryResponse(BaseModel):
    product_id: int
    product_name: str
    unit: str | None
    current_stock: int
    initial_stock: int
    initial_stock_source: str
    net_movements: int
    gap: int
    total_lines: int
    lines: list[StockHistoryLineRead]


@router.get(
    "/movements/{product_id}",
    response_model=StockHistoryResponse,
)
def stock_history(
    product_id: int,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _allowed: None = Depends(
        require_permission("stock.read")
    ),
):
    merchant_id = get_current_merchant(db)
    shop_id = get_current_shop_id(db)

    if merchant_id is None:
        raise HTTPException(status_code=401, detail="Commerce non résolu.")

    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne d'abord une boutique.",
        )

    history = get_stock_history(
        merchant_id=int(merchant_id),
        shop_id=int(shop_id),
        product_id=product_id,
        db=db,
        limit=limit,
    )
    if history is None:
        raise HTTPException(status_code=404, detail="Produit introuvable.")

    return StockHistoryResponse(
        **{
            **history.__dict__,
            "lines": [StockHistoryLineRead(**line.__dict__) for line in history.lines],
        }
    )
