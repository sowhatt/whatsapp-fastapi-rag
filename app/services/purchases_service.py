from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.supplier import Supplier
from app.schemas.purchase import PurchaseCreate, PurchaseItemCreate
from app.services.sales_service import _allocate_total, find_product_by_name
from app.services.due_date_service import resolve_due_date


class PurchaseServiceError(Exception):
    pass


@dataclass
class ResolvedPurchaseLine:
    product: Product
    quantity: int
    line_total: int


@dataclass
class ResolvedPurchase:
    supplier: Supplier
    product: Product
    quantity: int
    total_amount: int
    unit_cost: int
    paid_amount: int
    remaining_amount: int
    payment_channel: str
    due_date: object | None = None
    original_amount: int | None = None
    original_currency: str = "XOF"
    exchange_rate: Decimal | None = None
    lines: list[ResolvedPurchaseLine] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.lines:
            self.lines = [
                ResolvedPurchaseLine(
                    product=self.product,
                    quantity=self.quantity,
                    line_total=self.total_amount,
                )
            ]


def normalize_channel(value: str) -> str:
    lower = str(value or "").strip().lower()

    if lower in {
        "",
        "unknown",
        "inconnu",
        "non précisé",
        "non precise",
    }:
        return "unknown"

    # Valeurs spéciales conservées : "unknown" (canal non précisé, aucun
    # paiement inventé) et "credit" ; le reste suit le référentiel unique.
    from app.services.payment_channels import guess_channel

    if guess_channel(lower, default="") in {"mobile_money", "bank_transfer", "card"}:
        return guess_channel(lower)

    if "credit" in lower or "crédit" in lower or "dette" in lower:
        return "credit"

    if (
        "cash" in lower
        or "espèce" in lower
        or "espece" in lower
        or "comptant" in lower
    ):
        return "cash"

    return "unknown"


def find_supplier_by_name(name: str, db: Session) -> Supplier:
    supplier = db.query(Supplier).filter(Supplier.name.ilike(name)).first()
    if not supplier:
        raise PurchaseServiceError(f"Fournisseur introuvable : {name}")
    return supplier


def resolve_purchase_intent(intent: dict[str, Any], db: Session) -> ResolvedPurchase:
    if intent.get("type") != "purchase":
        raise PurchaseServiceError("L'intention fournie n'est pas un achat.")

    quantity = int(intent.get("quantity", 0))
    total_amount = int(intent.get("amount", 0))
    if total_amount <= 0:
        raise PurchaseServiceError("Montant invalide.")

    supplier = find_supplier_by_name(str(intent["supplier"]), db)
    payment_channel = normalize_channel(
        str(intent.get("payment") or "unknown")
    )

    raw_items = [
        dict(entry)
        for entry in (intent.get("items") or [])
        if entry.get("product")
    ]
    if len(raw_items) > 1:
        resolved_products: list[tuple[Product, int, int | None]] = []
        for entry in raw_items:
            entry_quantity = int(entry.get("quantity") or 0)
            if entry_quantity <= 0:
                raise PurchaseServiceError(
                    f"Quantité invalide pour {entry['product']}."
                )
            entry_product = find_product_by_name(str(entry["product"]), db)
            entry_amount = entry.get("amount")
            resolved_products.append(
                (
                    entry_product,
                    entry_quantity,
                    int(entry_amount) if entry_amount else None,
                )
            )

        item_amounts = [amount for (_, _, amount) in resolved_products]
        if all(amount is not None and amount > 0 for amount in item_amounts):
            line_totals = [int(amount) for amount in item_amounts]
            items_sum = sum(line_totals)
            if total_amount and total_amount != items_sum:
                raise PurchaseServiceError(
                    f"Les montants par produit ({items_sum} FCFA) ne "
                    f"correspondent pas au total annoncé ({total_amount} FCFA)."
                )
            total_amount = items_sum
        else:
            weights = [1 for _ in resolved_products]
            line_totals = _allocate_total(weights, total_amount)

        lines = [
            ResolvedPurchaseLine(
                product=line_product,
                quantity=line_quantity,
                line_total=line_total,
            )
            for (line_product, line_quantity, _), line_total in zip(
                resolved_products, line_totals
            )
        ]
        intent_paid_amount = intent.get("paid_amount")

        if intent_paid_amount is not None:
            paid_amount = int(intent_paid_amount)
        elif payment_channel == "credit":
            paid_amount = 0
        else:
            paid_amount = total_amount

        if paid_amount < 0:
            raise PurchaseServiceError(
                "Montant payé invalide."
            )

        if paid_amount > total_amount:
            raise PurchaseServiceError(
                "Le montant payé dépasse le montant total."
            )

        remaining_amount = (
            total_amount - paid_amount
        )
        return ResolvedPurchase(
            supplier=supplier,
            product=lines[0].product,
            quantity=lines[0].quantity,
            total_amount=total_amount,
            unit_cost=round(lines[0].line_total / lines[0].quantity) if lines[0].quantity else 0,
            paid_amount=paid_amount,
            remaining_amount=remaining_amount,
            payment_channel=payment_channel,
            due_date=resolve_due_date(
                intent.get("due_date")
            ),
            original_amount=int(intent.get("original_amount") or total_amount),
            original_currency=str(
                intent.get("original_currency")
                or intent.get("currency")
                or "XOF"
            ).upper(),
            exchange_rate=(
                Decimal(str(intent["exchange_rate"]))
                if intent.get("exchange_rate") is not None
                else Decimal("1")
            ),
            lines=lines,
        )

    if quantity <= 0:
        raise PurchaseServiceError("Quantité invalide.")

    product = find_product_by_name(str(intent["product"]), db)

    intent_paid_amount = intent.get("paid_amount")

    if intent_paid_amount is not None:
        paid_amount = int(intent_paid_amount)

    elif payment_channel == "credit":
        paid_amount = 0

    elif payment_channel in {
        "cash",
        "mobile_money",
        "card",
        "bank_transfer",
    }:
        paid_amount = total_amount

    else:
        # Canal inconnu + aucun montant payé explicitement :
        # ne jamais inventer un paiement complet.
        paid_amount = 0

    if paid_amount < 0:
        raise PurchaseServiceError(
            "Montant payé invalide."
        )

    if paid_amount > total_amount:
        raise PurchaseServiceError(
            "Le montant payé dépasse le montant total."
        )

    remaining_amount = (
        total_amount - paid_amount
    )

    return ResolvedPurchase(
        supplier=supplier,
        product=product,
        quantity=quantity,
        total_amount=total_amount,
        unit_cost=round(total_amount / quantity),
        paid_amount=paid_amount,
        remaining_amount=remaining_amount,
        payment_channel=payment_channel,
        due_date=resolve_due_date(
            intent.get("due_date")
        ),
        original_amount=int(intent.get("original_amount") or total_amount),
        original_currency=str(
            intent.get("original_currency")
            or intent.get("currency")
            or "XOF"
        ).upper(),
        exchange_rate=(
            Decimal(str(intent["exchange_rate"]))
            if intent.get("exchange_rate") is not None
            else Decimal("1")
        ),
    )


def build_purchase_create_payload(resolved: ResolvedPurchase) -> PurchaseCreate:
    return PurchaseCreate(
        supplier_id=resolved.supplier.id,
        items=[
            PurchaseItemCreate(
                product_id=line.product.id,
                quantity=line.quantity,
                unit_cost=(
                    round(line.line_total / line.quantity)
                    if line.quantity
                    else 0
                ),
                line_total=line.line_total,
            )
            for line in resolved.lines
        ],
        paid_amount=resolved.paid_amount,
        payment_channel=_purchase_payload_channel(resolved),
        due_date=getattr(resolved, "due_date", None),
        original_amount=resolved.original_amount,
        original_currency=resolved.original_currency,
        exchange_rate=resolved.exchange_rate,
    )


def _purchase_payload_channel(resolved) -> str:
    """Canal transmis à PurchaseCreate (référentiel unique).

    "credit" / "unknown" ne sont pas des canaux de trésorerie : sans montant
    payé, aucun règlement n'est créé et "cash" n'est qu'une valeur neutre ;
    avec un montant payé, on refuse plutôt que d'inventer un canal.
    """
    from app.services.payment_channels import canonical_channel

    channel = canonical_channel(resolved.payment_channel)
    if channel:
        return channel
    if int(resolved.paid_amount or 0) > 0:
        raise PurchaseServiceError(
            "Précise le moyen de paiement (espèces, Mobile Money, carte ou virement)."
        )
    return "cash"


def create_purchase_from_intent(intent: dict[str, Any], db: Session, create_purchase_func: Callable[[PurchaseCreate, Session], Any]) -> Any:
    payload = build_purchase_create_payload(resolve_purchase_intent(intent, db))
    payload.idempotency_key = intent.get("idempotency_key")
    return create_purchase_func(payload, db)


def preview_purchase_from_intent(intent: dict[str, Any], db: Session) -> dict[str, Any]:
    resolved = resolve_purchase_intent(intent, db)
    return {
        "supplier_id": resolved.supplier.id,
        "supplier_name": resolved.supplier.name,
        "product_id": resolved.product.id,
        "product_name": resolved.product.name,
        "quantity": resolved.quantity,
        "unit_cost": resolved.unit_cost,
        "total_amount": resolved.total_amount,
        "paid_amount": resolved.paid_amount,
        "remaining_amount": resolved.remaining_amount,
        "payment_channel": resolved.payment_channel,
        "stock_before": resolved.product.stock,
        "stock_after": resolved.product.stock + resolved.quantity,
    }
