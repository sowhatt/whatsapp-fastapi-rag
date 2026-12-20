from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PurchaseReception(Base):
    """Historique des réceptions d'un achat : qui a reçu quoi, quand.

    kind : « received » (marchandise rangée en stock) ou « undelivered »
    (reste marqué non livré par le fournisseur, sans entrée en stock).
    Pas de clés étrangères : la ligne d'historique reste lisible seule.
    """

    __tablename__ = "purchase_receptions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    shop_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    purchase_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    purchase_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False, default="received", server_default="received")
    sale_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
