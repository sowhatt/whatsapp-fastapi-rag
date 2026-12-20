from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PurchaseItemCreate(BaseModel):
    product_id: int
    quantity: int
    unit_cost: int
    # Conserve le total exact de la ligne lorsque le coût unitaire
    # ne permet pas de le reconstruire sans écart d'arrondi.
    line_total: int | None = None


class PurchaseCreate(BaseModel):
    payment_effective_at: datetime | None = None
    from app.services.finance_time import aware as _aware
    _effective = field_validator('payment_effective_at')(_aware)
    # R6 : date de l'achat, facultative (défaut : maintenant). Sert à created_at.
    occurred_at: datetime | None = None

    @field_validator('occurred_at')
    @classmethod
    def _occurred(cls, value):
        from datetime import timedelta, timezone
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Date d'achat avec fuseau ou décalage UTC obligatoire")
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("La date d'achat ne peut pas être dans le futur (tolérance 5 minutes)")
        return value.astimezone(timezone.utc)
    idempotency_key: str | None = Field(default=None, min_length=16, max_length=128, pattern=r"^[A-Za-z0-9:_-]+$")
    supplier_id: int | None = None
    items: list[PurchaseItemCreate]
    paid_amount: int = 0
    payment_channel: str = "cash"
    # Référence de la transaction (ID Mobile Money, n° de virement…), facultative.
    payment_reference: str | None = Field(default=None, max_length=100)
    due_date: date | None = None
    # « separate » : la marchandise n'entre pas en stock à l'achat, on l'approvisionne ensuite.
    reception: Literal["immediate", "separate"] = "immediate"

    # total_amount sera toujours recalculé dans la devise comptable de la boutique.
    original_amount: int | None = None
    original_currency: str = "XOF"
    exchange_rate: Decimal | None = None

    @field_validator("payment_channel", mode="before")
    @classmethod
    def _canal_paiement_payment_channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class PurchaseRead(BaseModel):
    currency_code: str | None = None
    id: int
    supplier_id: int | None
    total_amount: int
    paid_amount: int
    remaining_amount: int
    status: str
    original_amount: int | None = None
    original_currency: str = "XOF"
    exchange_rate: Decimal | None = None
    due_date: date | None = None
    created_at: datetime
    # R5 : après annulation, argent déjà versé au fournisseur à récupérer (avoir).
    refundable_amount: int = 0
    reception_mode: str = "immediate"
    # Quantité restant à approvisionner (achats en réception séparée).
    pending_quantity: int = 0

    model_config = {"from_attributes": True}


class CancelPurchasePayload(BaseModel):
    reason: str


class ReceiveLine(BaseModel):
    purchase_item_id: int
    quantity: int = Field(gt=0)
    # Prix de vente unitaire confirmé ou modifié à la réception (facultatif).
    sale_price: int | None = Field(default=None, ge=0)


class ReceivePayload(BaseModel):
    lines: list[ReceiveLine] = Field(min_length=1)


class UndeliveredPayload(BaseModel):
    purchase_item_id: int
    quantity: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=160)
