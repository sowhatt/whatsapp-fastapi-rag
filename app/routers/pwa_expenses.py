from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.financial_entry import FinancialEntry
from app.models.shop import Shop
from app.models.shop_operation import ShopOperation
from app.rbac import current_has_permission, require_permission
from app.schemas.financial_entry import FinancialEntryCreate
from app.routers.financial_entries import create_financial_entry
from app.services.shop_context_service import get_current_shop_id
from app.services.analytics_service import refresh_shop_analytics
from app.schemas.expense_scan import ExpenseScanResponse
from app.services.expense_scan_service import ExpenseScanError, analyze_expense_image

router = APIRouter(prefix="/expenses", tags=["PWA dépenses"])

MAX_EXPENSE_IMAGE_BYTES = 12 * 1024 * 1024

ALLOWED_EXPENSE_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
}


def _require_expense_writer(db: Session) -> None:
    if not current_has_permission(db, "expense.create"):
        raise HTTPException(
            status_code=403,
            detail="Seuls le propriétaire et le manager peuvent enregistrer une dépense.",
        )


@router.post("/scan", response_model=ExpenseScanResponse)
async def scan_expense(
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("report.read")),
):
    _require_expense_writer(db)

    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne d'abord une boutique.",
        )

    content_type = (
        (image.content_type or "")
        .split(";", 1)[0]
        .strip()
        .lower()
    )

    if content_type not in ALLOWED_EXPENSE_IMAGE_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Format d'image non pris en charge.",
        )

    image_bytes = await image.read(MAX_EXPENSE_IMAGE_BYTES + 1)

    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="Image vide.",
        )

    if len(image_bytes) > MAX_EXPENSE_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Image trop volumineuse.",
        )

    try:
        result = analyze_expense_image(
            image_bytes=image_bytes,
            content_type=content_type,
        )
    except ExpenseScanError as exc:
        print("EXPENSE SCAN ERROR:", str(exc))
        raise HTTPException(
            status_code=503,
            detail="Analyse du justificatif indisponible. Réessaie dans quelques instants.",
        ) from exc

    _convert_scan_to_shop_currency(result, _shop_currency(db), db)

    return ExpenseScanResponse(
        result=result,
        requires_confirmation=True,
    )


def _convert_scan_to_shop_currency(result, shop_currency: str | None, db: Session) -> None:
    """Un ticket en € dans une boutique en FCFA : on convertit le montant lu.

    Sans cela, « 82,00 € » serait enregistré comme 82 FCFA.
    """
    from decimal import ROUND_HALF_UP, Decimal

    from app.services.currency_service import CurrencyServiceError, convert_currency

    detected = (result.currency or "").strip().upper()
    target = (shop_currency or "").strip().upper()
    if not detected or not target or detected == target or not result.amount:
        return
    try:
        converted, rate = convert_currency(
            amount=Decimal(str(result.amount)), from_code=detected, to_code=target, db=db
        )
    except (CurrencyServiceError, Exception):
        result.conversion_failed = True
        return
    result.original_amount = result.amount
    result.original_currency = detected
    result.rate = float(rate)
    result.amount = int(converted.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    result.currency = target



def _expense_query(db: Session):
    shop_id = get_current_shop_id(db)

    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne d'abord une boutique.",
        )

    return (
        db.query(FinancialEntry)
        .join(
            ShopOperation,
            (ShopOperation.entity_type == "financial_entry")
            & (ShopOperation.entity_id == FinancialEntry.id),
        )
        .filter(
            ShopOperation.shop_id == shop_id,
            FinancialEntry.entry_type == "expense",
        )
    )


@router.get("")
def list_expenses(
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("report.read")),
):
    rows = (
        _expense_query(db)
        .order_by(FinancialEntry.created_at.desc())
        .all()
    )
    shop_currency = _shop_currency(db)
    return [_serialize_expense(row, shop_currency) for row in rows]


def _shop_currency(db: Session) -> str | None:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        return None
    shop = db.get(Shop, shop_id)
    return getattr(shop, "currency_code", None) if shop else None


def _serialize_expense(row: FinancialEntry, shop_currency: str | None) -> dict:
    """Devise : celle de la dépense si stockée, sinon celle de la boutique."""
    return {
        "id": row.id,
        "amount": row.amount,
        "channel": row.channel,
        "label": row.label,
        "category": row.category,
        "note": row.note,
        "currency_code": row.currency_code or shop_currency,
        "created_at": row.created_at.isoformat()
        if row.created_at
        else None,
    }


@router.get("/categorize")
def categorize_expense(text: str = "", _allowed: None = Depends(require_permission("report.read"))):
    """Catégorie suggérée pour un libellé saisi (« Facture restaurant » → restauration)."""
    from app.services.expense_categorizer import guess_from_text
    return {"category": guess_from_text(text)}


@router.post("")
def create_expense(
    payload: FinancialEntryCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("report.read")),
):
    _require_expense_writer(db)

    if payload.entry_type != "expense":
        raise HTTPException(
            status_code=400,
            detail="Cette route accepte uniquement les dépenses.",
        )

    if not (payload.category or "").strip():
        from app.services.expense_categorizer import categorize
        payload.category = categorize(None, payload.label, payload.note)

    entry = create_financial_entry(payload, db)

    # La création est déjà commitée par create_financial_entry().
    # On rafraîchit ensuite les vues BI02 afin que le cockpit
    # Accueil / Finance reflète immédiatement la dépense.
    refresh_shop_analytics(db)
    db.commit()

    return _serialize_expense(entry, _shop_currency(db))
