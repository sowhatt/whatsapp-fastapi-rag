from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PriceRequest(Base):
    """Demande de prix d'un vendeur, à valider par un gérant ou le propriétaire.

    Pas de clés étrangères : la ligne reste lisible même si le produit ou
    l'utilisateur évolue. L'accord vaut pour un produit, un prix et une
    quantité maximale, une seule fois, jusqu'à ``expires_at``.
    """

    __tablename__ = "price_change_requests"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    shop_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    catalog_price: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_price: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    # pending, approved, rejected, cancelled, used (« expired » est calculé à la lecture)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(160), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_sale_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
