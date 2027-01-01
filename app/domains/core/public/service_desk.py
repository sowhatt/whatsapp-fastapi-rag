"""Prestations du Shop (coiffure, couture, plomberie…), vues par Online.

Les tables `service_sheets`, `service_settings`, `appointments` et `quotes` appartiennent au Shop
(sa migration 021). Online les lit par colonnes explicites et marche sans elles : il peut être
déployé avant ou après le Shop.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, column, inspect, select, table, text
from sqlalchemy.orm import Session

from app.models.merchant import Merchant
from app.services import agenda_slots
from app.services.trades import trade_of

_KINDS = {"starts_at": DateTime, "created_at": DateTime, "valid_until": Date, "details": JSON, "items": JSON,
          "price_from": Boolean, "is_quote_line": Boolean, "online_booking": Boolean, "is_public": Boolean, "latitude": Float, "longitude": Float}
_TEXT = {"trade", "place", "open_days", "kind", "customer_name", "customer_phone", "address", "notes", "status",
         "source", "business_timezone", "currency_code", "public_token", "landmark"}


def _table(name: str, columns: str):
    return table(name, *(column(c, _KINDS.get(c, String if c in _TEXT else Integer)) for c in columns.split()))


sheets = _table("service_sheets", "merchant_id product_id trade duration_minutes place price_from is_quote_line details")
settings = _table("service_settings", "merchant_id shop_id open_days opens_at closes_at capacity online_booking")
locations = _table("shop_locations", "shop_id latitude longitude landmark is_public")
appointments = _table("appointments", "id merchant_id shop_id kind product_id customer_name customer_phone starts_at "
                      "duration_minutes place address notes status source created_at")
quotes = _table("quotes", "id merchant_id shop_id number trade customer_name customer_phone details items total_amount "
                "deposit_amount currency_code status notes source public_token created_at")

_shops = _table("shops", "id business_timezone")  # colonne du Shop, absente du modèle d'Online

_ready: set[str] = set()  # bases où les tables ont déjà été vues (elles ne sont jamais retirées à chaud)


class ServiceInfo(NamedTuple):
    trade: str
    minutes: int
    place: str
    price_from: bool
    is_quote_line: bool
    details: dict


def tables_ready(db: Session) -> bool:
    bind = db.get_bind()
    key = str(bind.engine.url)
    if key in _ready and bind.dialect.name == "postgresql":
        return True
    if bind.dialect.name == "postgresql":
        # Une lecture refusée annulerait la transaction de la commande : on demande d'abord.
        ready = bool(db.execute(text(
            "SELECT has_table_privilege(to_regclass('service_sheets'), 'SELECT')")).scalar())
    else:
        ready = inspect(db.connection()).has_table("service_sheets")
    if ready:
        _ready.add(key)
    return ready


def services_of(*, merchant_id: int, db: Session, product_id: int | None = None) -> dict[int, ServiceInfo]:
    """{produit: sa prestation} ; vide si le Shop n'a pas cette fonction. Un produit absent est une marchandise."""
    if merchant_id is None or not tables_ready(db):
        return {}
    c = sheets.c
    query = select(c.product_id, c.trade, c.duration_minutes, c.place, c.price_from, c.is_quote_line, c.details
                   ).where(c.merchant_id == merchant_id)
    if product_id is not None:
        query = query.where(c.product_id == product_id)
    # Le métier choisi aujourd'hui décide des mots et des questions, même pour un service créé sous un autre.
    trade = merchant_trade(merchant_id=merchant_id, db=db)
    return {row[0]: ServiceInfo(trade or row[1], *row[2:6], row[6] or {}) for row in db.execute(query)}


def merchant_trade(*, merchant_id: int, db: Session) -> str | None:
    """Le métier choisi dans les paramètres du Shop, ou None pour un commerce de marchandises."""
    return trade_of(db.query(Merchant.business_type).filter(Merchant.id == merchant_id).scalar())


def agenda_settings(*, shop_id: int, db: Session) -> dict:
    c = settings.c
    row = db.execute(select(c.open_days, c.opens_at, c.closes_at, c.capacity, c.online_booking)
                     .where(c.shop_id == shop_id)).first()
    return dict(row._mapping) if row else {**agenda_slots.DEFAULT_HOURS, "online_booking": True}


def public_location(*, shop_id: int, db: Session) -> dict | None:
    """Position et repère, seulement si le commerçant a choisi de les montrer. La table vient de la migration 023 du Shop."""
    key = f"{db.get_bind().engine.url}#locations"
    if key not in _ready:
        if db.get_bind().dialect.name == "postgresql":
            found = db.execute(text("SELECT has_table_privilege(to_regclass('shop_locations'), 'SELECT')")).scalar()
        else:
            found = inspect(db.connection()).has_table("shop_locations")
        if not found:
            return None
        if db.get_bind().dialect.name == "postgresql":
            _ready.add(key)
    c = locations.c
    row = db.execute(select(c.latitude, c.longitude, c.landmark).where(c.shop_id == shop_id, c.is_public.is_(True))).first()
    return dict(row._mapping) if row else None


def saved_hours(*, shop_id: int, db: Session) -> dict | None:
    """Les horaires enregistrés par le commerçant, ou None s'il n'a jamais réglé son agenda."""
    c = settings.c
    row = db.execute(select(c.open_days, c.opens_at, c.closes_at).where(c.shop_id == shop_id)).first()
    return dict(row._mapping) if row else None


def shop_now(*, shop_id: int, db: Session) -> datetime:
    """L'heure qu'il est dans la boutique, sans fuseau : c'est ainsi que l'agenda enregistre ses rendez-vous."""
    name = db.execute(select(_shops.c.business_timezone).where(_shops.c.id == shop_id)).scalar()
    try:
        zone = ZoneInfo(name or "Africa/Porto-Novo")
    except Exception:  # noqa: BLE001 - fuseau mal saisi : la réservation reste possible
        zone = ZoneInfo("Africa/Porto-Novo")
    return datetime.now(zone).replace(tzinfo=None, microsecond=0)


def busy_between(*, shop_id: int, since: datetime, until: datetime, db: Session) -> list[tuple[datetime, int]]:
    c = appointments.c
    # Un rendez-vous dure au plus une journée.
    return [(row[0], row[1]) for row in db.execute(select(c.starts_at, c.duration_minutes).where(
        c.shop_id == shop_id, c.status.in_(agenda_slots.BUSY),
        c.starts_at >= since - timedelta(days=1), c.starts_at < until))]
