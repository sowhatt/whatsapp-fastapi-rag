from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PushDailyDigest(Base):
    """Bilan du jour déjà envoyé pour une boutique (anti-doublon). Sans clés étrangères."""

    __tablename__ = "push_daily_digests"
    __table_args__ = (UniqueConstraint("shop_id", "digest_date", name="ux_push_daily_digests_shop_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(Integer, nullable=False)
    digest_date: Mapped[date] = mapped_column(Date, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
