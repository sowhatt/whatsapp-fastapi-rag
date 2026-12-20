from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SESSION_STATUSES = (
    "DRAFT", "COUNTING", "REVIEW", "APPROVED", "APPLIED", "CLOSED", "REJECTED", "CANCELLED",
)
SESSION_KINDS = ("baseline", "daily", "partial", "full")
LINE_STATUSES = (
    "pending", "counted", "skipped", "not_found", "matched", "review", "approved", "rejected", "applied",
)


class InventorySession(Base):
    """Une session de comptage pour une boutique (T2, migration 019).

    Compter ne modifie jamais le stock : seul l'ajustement approuvé, en delta, appliqué
    une fois par `inventory_count.apply_session`, écrit dans le journal de stock.
    """

    __tablename__ = "inventory_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','COUNTING','REVIEW','APPROVED','APPLIED','CLOSED','REJECTED','CANCELLED')",
            name="ck_inventory_sessions_status",
        ),
        CheckConstraint(
            "kind IN ('baseline','daily','partial','full')", name="ck_inventory_sessions_kind"
        ),
        CheckConstraint("mode IN ('alone','staff')", name="ck_inventory_sessions_mode"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="COUNTING")
    mode: Mapped[str] = mapped_column(String(8), nullable=False, default="staff")
    blind: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    applied_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Vrai si au moins une ligne a été approuvée par la personne qui l'a comptée (jamais masqué).
    self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class InventoryLine(Base):
    """Un produit compté dans une session."""

    __tablename__ = "inventory_lines"
    __table_args__ = (
        UniqueConstraint("session_id", "product_id", "attempt", name="uq_inventory_line_attempt"),
        CheckConstraint(
            "status IN ('pending','counted','skipped','not_found','matched','review','approved','rejected','applied')",
            name="ck_inventory_lines_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("inventory_sessions.id"), nullable=False, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")

    counted_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    counted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)

    # Calculés au rapprochement : stock de la boutique à l'instant du comptage.
    expected_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variance: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variance_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Probabilité d'inclusion dans le tirage du jour (conservée dès la V1).
    inclusion_probability: Mapped[float | None] = mapped_column(Float, nullable=True)

    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    adjustment_movement_id: Mapped[int | None] = mapped_column(ForeignKey("stock_movements.id"), nullable=True)
