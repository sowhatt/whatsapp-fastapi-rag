from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator
from app.services.finance_time import aware


class SaleItemCreate(BaseModel):
    product_id: int
    quantity: int
    unit_price: int | None = None
    line_total: int | None = None
    # Motif d'un prix différent du catalogue (facultatif côté serveur).
    price_reason: str | None = Field(default=None, max_length=160)
    # Accord d'un gérant pour un vendeur qui ne peut pas changer le prix seul.
    price_request_id: int | None = None


class PaymentSplit(BaseModel):
    channel: str
    amount: int = Field(gt=0)
    reference: str | None = Field(default=None, max_length=100)

    @field_validator("channel", mode="before")
    @classmethod
    def _split_channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class SaleCreate(BaseModel):
    occurred_at: datetime | None = None
    _occurred = field_validator("occurred_at")(aware)
    customer_id: int | None = None
    items: list[SaleItemCreate]
    paid_amount: int = 0
    payment_channel: str = "cash"
    # Référence de la transaction de l'acompte (ID Mobile Money…), facultative.
    payment_reference: str | None = Field(default=None, max_length=100)
    due_date: date | None = None
    # Plusieurs moyens de paiement pour une même vente (somme = paid_amount). Absent : un seul paiement.
    payment_splits: list[PaymentSplit] | None = None

    # Identifiant immuable généré côté PWA pour une vente offline.
    # None pour les ventes online classiques.
    offline_sale_id: str | None = None

    @field_validator("payment_channel", mode="before")
    @classmethod
    def _canal_paiement_payment_channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class OfflineSaleSyncCreate(BaseModel):
    shop_id: int
    sale: SaleCreate


class SaleRead(BaseModel):
    currency_code: str | None = None
    id: int
    sale_number: int | None = None
    customer_id: int | None
    total_amount: int
    paid_amount: int
    remaining_amount: int
    status: str
    due_date: date | None = None
    offline_sale_id: str | None = None
    created_at: datetime
    last_reminder_at: datetime | None = None
    reminder_count: int = 0

    model_config = {"from_attributes": True}
