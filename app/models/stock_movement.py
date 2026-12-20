from datetime import datetime
from sqlalchemy import Index, Integer, DateTime, String, ForeignKey, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        # Une clé d'idempotence ne peut produire qu'un seul mouvement par commerçant (migration 019).
        Index(
            "uq_stock_movements_merchant_idem",
            "merchant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_stock_movements_shop_product", "shop_id", "product_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    movement_type: Mapped[str] = mapped_column(String(50))
    quantity: Mapped[int] = mapped_column(Integer)
    reference_type: Mapped[str] = mapped_column(String(50))
    reference_id: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # T2 (migration 019). Tous nullables : les mouvements antérieurs ne sont pas réécrits.
    shop_id: Mapped[int | None] = mapped_column(ForeignKey("shops.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    # Heure de l'ÉVÉNEMENT (la vente), distincte de created_at (heure d'insertion).
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
