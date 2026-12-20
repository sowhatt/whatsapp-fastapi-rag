from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from app.services.finance_time import aware


class SupplierPaymentCreate(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$')
    effective_at: datetime | None = None
    _effective = field_validator('effective_at')(aware)
    purchase_id: int
    supplier_id: int | None = None
    amount: int
    channel: str
    reference: str | None = None

    @field_validator("channel", mode="before")
    @classmethod
    def _canal_paiement_channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class SupplierPaymentRead(BaseModel):
    currency_code: str | None = None
    idempotency_key: str | None = None
    merchant_id: int | None = None
    shop_id: int | None = None
    effective_at: datetime | None = None
    effective_at_source: str | None = None
    allocations: list[dict] | None = None
    id: int
    purchase_id: int
    supplier_id: int | None
    amount: int
    channel: str
    reference: str | None = None

    model_config = {"from_attributes": True}