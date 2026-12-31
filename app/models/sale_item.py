from sqlalchemy import Integer, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class SaleItem(Base):
    __tablename__ = "sale_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[int] = mapped_column(Integer, default=0)

    # Coût d'achat figé au moment de la vente.
    # Indispensable pour calculer une marge historique fiable.
    unit_cost_snapshot: Mapped[int] = mapped_column(Integer, default=0)

    # Trace des changements de prix : prix catalogue au moment de la vente,
    # auteur du changement et motif. NULL sur les ventes antérieures.
    catalog_price_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_changed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_change_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # Gérant ou propriétaire qui a validé la demande de prix d'un vendeur.
    price_approved_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Prestation : part du coût qui est du temps de travail (pas une sortie d'argent).
    labour_cost_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)

    line_total: Mapped[int] = mapped_column(Integer, default=0)
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)
    remaining_amount: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="credit")