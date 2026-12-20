from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ClosingNotification(Base):
    """Journal de l'envoi automatique du résumé de clôture (un seul par session de caisse)."""

    __tablename__ = "closing_notifications"
    __table_args__ = (
        UniqueConstraint("cash_session_id", name="uq_closing_notifications_session"),
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'not_configured', 'skipped')",
            name="ck_closing_notifications_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    cash_session_id: Mapped[int] = mapped_column(ForeignKey("cash_sessions.id"), nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(30), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
