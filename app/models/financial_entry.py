from datetime import datetime
from sqlalchemy import Integer, DateTime, String, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class FinancialEntry(Base):
    __tablename__ = "financial_entries"

    currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True, index=True)
    entry_type: Mapped[str] = mapped_column(String(20))  # income, expense, transfer, adjustment
    amount: Mapped[int] = mapped_column(Integer, default=0)
    channel: Mapped[str] = mapped_column(String(30), default="cash")  # cash, mobile_money, card, bank_transfer (app.services.payment_channels)
    label: Mapped[str] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    origin_kind: Mapped[str] = mapped_column(String(20), default="manual")  # manual, linked
    reference_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reference_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)