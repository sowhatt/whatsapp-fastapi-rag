from datetime import date, datetime, timezone
from sqlalchemy import Integer, ForeignKey, DateTime, Date, String, Numeric, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class Purchase(Base):
    __tablename__ = "purchases"

    currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # « immediate » : le stock entre à l'achat ; « separate » : on approvisionne ensuite.
    reception_mode: Mapped[str] = mapped_column(String(10), default="immediate", server_default="immediate", nullable=False)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True, index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    total_amount: Mapped[int] = mapped_column(Integer, default=0)
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)
    remaining_amount: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="credit")

    due_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    # Devise d'origine de l'achat.
    # total_amount reste toujours la valeur comptable en XOF.
    original_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="XOF",
    )
    exchange_rate: Mapped[float | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # R5 : trace de l'annulation (argent déjà versé au fournisseur à récupérer).
    cancellation: Mapped["PurchaseCancellation | None"] = relationship(
        "PurchaseCancellation", uselist=False, lazy="selectin", viewonly=True,
    )

    @property
    def refundable_amount(self) -> int:
        """Montant déjà versé au fournisseur, à récupérer (avoir) après annulation."""
        return int(self.cancellation.refundable_amount) if self.cancellation else 0


class PurchaseCancellation(Base):
    """Annulation d'un achat, équivalent de SaleCancellation côté vente.

    payable_waived : reste dû au fournisseur effacé de la dette.
    refundable_amount : argent déjà versé au fournisseur, à récupérer (avoir).
    shop_id / actor_user_id sans clé étrangère : le modèle reste chargeable seul
    (tests SQLite qui ne déclarent pas shops ni merchant_users).
    """
    __tablename__ = "purchase_cancellations"
    __table_args__ = (
        CheckConstraint("payable_waived >= 0 AND refundable_amount >= 0", name="ck_purchase_cancellation_amounts"),
    )
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), primary_key=True, autoincrement=False)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True)
    shop_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payable_waived: Mapped[int] = mapped_column(Integer)
    refundable_amount: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(1000))
    cancelled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
