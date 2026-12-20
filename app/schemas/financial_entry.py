from pydantic import BaseModel, field_validator


class FinancialEntryCreate(BaseModel):
    entry_type: str
    amount: int
    channel: str = "cash"
    label: str
    category: str | None = None
    note: str | None = None

    @field_validator("channel", mode="before")
    @classmethod
    def _canal_paiement_channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class FinancialEntryRead(BaseModel):
    currency_code: str | None = None
    id: int
    entry_type: str
    amount: int
    channel: str
    label: str
    category: str | None = None
    note: str | None = None
    origin_kind: str
    reference_type: str | None = None
    reference_id: int | None = None

    model_config = {"from_attributes": True}