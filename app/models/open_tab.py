from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OpenTab(Base):
    """
    Une addition en cours pour une table (usage restaurant/bar) :
    accumule des articles au fil des commandes, consultable à tout
    moment, soldée en une seule fois à la fin — contrairement à une
    vente classique qui est un événement fermé et immédiat.

    Une seule table ouverte à la fois par nom de table et par
    commerce (contrainte applicative, pas en base) : "Table 3" reste
    la même addition tant qu'elle n'a pas été soldée.
    """

    __tablename__ = "open_tabs"
    __table_args__ = (
        # Une seule note ouverte par nom de table et par boutique.
        Index(
            "uq_open_tabs_shop_table_open", "shop_id", text("lower(table_name)"), unique=True,
            sqlite_where=text("status = 'open' AND shop_id IS NOT NULL"),
            postgresql_where=text("status = 'open' AND shop_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True, index=True)
    table_name: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(20), default="open", server_default="open")
    total_amount: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Migration 020 (Whatzabi Bar).
    shop_id: Mapped[int | None] = mapped_column(ForeignKey("shops.id"), nullable=True, index=True)
    server_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    closed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    covers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Clé interne de la vente créée à l'encaissement (jamais exposée).
    sale_key: Mapped[str | None] = mapped_column(String(80), nullable=True)


class OpenTabItem(Base):
    """
    Une ligne ajoutée à une addition en cours (ex. "2 bières"). Le
    nom du produit est dupliqué depuis le catalogue au moment de
    l'ajout (plutôt que de ne garder qu'une référence), pour que
    l'addition reste lisible même si le produit est renommé plus
    tard.
    """

    __tablename__ = "open_tab_items"
    __table_args__ = (UniqueConstraint("tab_id", "idempotency_key", name="uq_open_tab_items_idem"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"), nullable=True, index=True)
    tab_id: Mapped[int] = mapped_column(ForeignKey("open_tabs.id"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    line_total: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Migration 020 (Whatzabi Bar). Une ligne n'est jamais supprimée : elle est annulée.
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    note: Mapped[str | None] = mapped_column(String(120), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    voided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # Migration 021 (B1) : ligne encaissée (division de la note).
    # Migration 022 (B2) : bon de préparation.
    station: Mapped[str] = mapped_column(String(10), default="bar", server_default="bar")
    prep_status: Mapped[str] = mapped_column(String(10), default="ordered", server_default="ordered", index=True)
    prep_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    served_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_sale_id: Mapped[int | None] = mapped_column(ForeignKey("sales.id"), nullable=True)


class DiningTable(Base):
    """Une table (ou un emplacement) du plan de salle d'une boutique."""

    __tablename__ = "dining_tables"
    __table_args__ = (UniqueConstraint("shop_id", "name", name="uq_dining_tables_shop_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    zone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class TabPayment(Base):
    """Un encaissement (total ou partiel) d'une note : une vente par encaissement, rejouable par sa clé."""

    __tablename__ = "tab_payments"
    __table_args__ = (UniqueConstraint("tab_id", "pay_key", name="uq_tab_payments_key"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    tab_id: Mapped[int] = mapped_column(ForeignKey("open_tabs.id"), nullable=False, index=True)
    pay_key: Mapped[str] = mapped_column(String(60), nullable=False)
    sale_key: Mapped[str] = mapped_column(String(80), nullable=False)
    paid_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True, index=True)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class ServerShift(Base):
    """Clôture d'un serveur : espèces attendues (ses encaissements) contre espèces déclarées."""

    __tablename__ = "server_shifts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("merchant_users.id"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    expected_cash: Mapped[int] = mapped_column(Integer, nullable=False)
    counted_cash: Mapped[int] = mapped_column(Integer, nullable=False)
    variance: Mapped[int] = mapped_column(Integer, nullable=False)
    variance_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    breakdown: Mapped[str | None] = mapped_column(String(600), nullable=True)  # JSON : encaissé par moyen, ardoise, annulations
    review_status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("merchant_users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
