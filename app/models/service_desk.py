from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ServiceSheet(Base):
    """Fait d'un produit une prestation : durée, coût calculé, champs du métier, pas de stock."""

    __tablename__ = "service_sheets"
    __table_args__ = (UniqueConstraint("product_id", name="uq_service_sheets_product"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    trade: Mapped[str] = mapped_column(String(40), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    # Valeur d'une heure de travail, dans la devise de la boutique.
    hour_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Part du temps dans le coût (products.purchase_price = temps + fournitures).
    labour_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    place: Mapped[str] = mapped_column(String(10), nullable=False, default="shop")
    price_from: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Réservée aux lignes libres des devis : jamais proposée à la vente.
    is_quote_line: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supplies: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now())


class ServiceSettings(Base):
    """Horaires et réglages de l'agenda d'une boutique."""

    __tablename__ = "service_settings"
    __table_args__ = (UniqueConstraint("shop_id", name="uq_service_settings_shop"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False)
    hour_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Jours ouverts : « 123456 » = lundi à samedi.
    open_days: Mapped[str] = mapped_column(String(7), nullable=False, default="123456")
    # Minutes depuis minuit, heure de la boutique.
    opens_at: Mapped[int] = mapped_column(Integer, nullable=False, default=540)
    closes_at: Mapped[int] = mapped_column(Integer, nullable=False, default=1140)
    # Nombre de clients pris en même temps.
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    online_booking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ShopLocation(Base):
    """Où se trouve l'atelier. Montré aux clients seulement si le commerçant le choisit : certains travaillent chez eux."""

    __tablename__ = "shop_locations"
    __table_args__ = (UniqueConstraint("shop_id", name="uq_shop_locations_shop"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float(53), nullable=True)
    landmark: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class CustomerMeasures(Base):
    """Mesures gardées dans la fiche du client, par personne : un même téléphone sert souvent à toute la famille."""

    __tablename__ = "customer_measures"
    __table_args__ = (UniqueConstraint("customer_id", "person", name="uq_customer_measures_person"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    person: Mapped[str] = mapped_column(String(100), nullable=False)
    # {"chest": [98, "2026-12-31"]} : le chiffre, et le jour où il a été noté.
    values: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now(), onupdate=datetime.utcnow)


class Quote(Base):
    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("merchant_id", "number", name="uq_quotes_number"),
        UniqueConstraint("public_token", name="uq_quotes_public_token"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    trade: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # [{product_id, label, quantity, unit_price, unit_cost}] : figé, une fiche modifiée ne change pas un devis.
    items: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deposit_amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False)
    # requested (demandé en ligne), draft, sent, accepted, refused, sold
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="shop")
    public_token: Mapped[str] = mapped_column(String(64), nullable=False)
    sale_id: Mapped[int | None] = mapped_column(ForeignKey("sales.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Suivi d'une commande acceptée (métiers à délai) : date promise et étape, voir trades.stages_of.
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    stage_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Demande en ligne : heure à laquelle le téléphone du commerçant a été prévenu.
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now())


class QuoteFollower(Base):
    """Téléphone d'un client qui suit sa commande : il est prévenu quand l'étape change."""

    __tablename__ = "quote_followers"
    __table_args__ = (UniqueConstraint("quote_id", "endpoint", name="uq_quote_followers_device"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(1000), nullable=False)
    p256dh: Mapped[str] = mapped_column(String(255), nullable=False)
    auth: Mapped[str] = mapped_column(String(255), nullable=False)
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now())
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    quote_id: Mapped[int | None] = mapped_column(ForeignKey("quotes.id"), nullable=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Heure locale de la boutique, sans fuseau : 10 h reste 10 h.
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    place: Mapped[str] = mapped_column(String(10), nullable=False, default="shop")
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # requested (demandé en ligne), confirmed, done, cancelled, missed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="shop")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now())
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
