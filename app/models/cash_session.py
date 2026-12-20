from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CashSession(Base):
    """Une session de caisse : du comptage d'ouverture au comptage de fermeture, par boutique.

    L'unicité « une seule caisse ouverte par boutique » est garantie par un index
    partiel créé dans la migration 011 (volontairement absent des métadonnées).
    """

    __tablename__ = "cash_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="ck_cash_sessions_status"),
        CheckConstraint("opening_float >= 0", name="ck_cash_sessions_float"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")

    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opened_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    opening_float: Mapped[int] = mapped_column(Integer, nullable=False)
    opening_note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)

    # Détail figé à la fermeture (espèces uniquement).
    receipts_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    other_income_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expenses_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    suppliers_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    refunds_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variance: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variance_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    review_status: Mapped[str | None] = mapped_column(String(10), nullable=True)  # pending / approved
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
