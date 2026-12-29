from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProductDetailLink(Base):
    """Produit vendu au détail, sorti d'un produit en gros (1 sac = 50 kg).

    Chaque unité garde sa fiche, son prix et son stock entier : les ventes passées et
    leur unité ne changent jamais. Seule l'ouverture d'un sac relie les deux stocks.
    """

    __tablename__ = "product_detail_links"
    __table_args__ = (
        UniqueConstraint("product_id", name="uq_product_detail_links_product"),
        CheckConstraint("units_per_parent BETWEEN 2 AND 100000", name="ck_product_detail_links_units"),
        CheckConstraint("parent_product_id <> product_id", name="ck_product_detail_links_distinct"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    parent_product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    units_per_parent: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, server_default=func.now()
    )
