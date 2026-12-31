"""Prestations, agenda et devis des métiers de service."""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.tenant import get_current_merchant
from app.models.customer import Customer
from app.models.product import Product
from app.models.service_desk import Appointment, CustomerMeasures, Quote, ServiceSettings, ServiceSheet, ShopLocation
from app.models.shop import Shop
from app.services import agenda_slots
from app.services.trades import stages_of

# Une prestation n'a pas de stock : elle est toujours vendable.
ALWAYS_AVAILABLE = 1_000_000
QUOTE_LINE_NAME = "Prestation sur devis"

# À ajouter aux requêtes SQL sur `products` qui parlent de stock.
NOT_SERVICE_SQL = " AND NOT EXISTS (SELECT 1 FROM service_sheets sv WHERE sv.product_id = products.id)"


def sheet_of(db: Session, product_id: int) -> ServiceSheet | None:
    query = db.query(ServiceSheet).filter(ServiceSheet.product_id == product_id)
    merchant_id = get_current_merchant(db)
    if merchant_id is not None:
        query = query.filter(ServiceSheet.merchant_id == merchant_id)
    return query.first()


def is_service(db: Session, product_id: int) -> bool:
    return sheet_of(db, product_id) is not None


def service_ids(db: Session):
    """Sous-requête : fiches produits qui sont des prestations."""
    return db.query(ServiceSheet.product_id)


def round_div(amount: int, count: int) -> int:
    return (2 * int(amount) + count) // (2 * count)


def cost_of(db: Session, minutes: int, hour_value: int, supplies: list[dict]) -> tuple[int, int, list[dict]]:
    """(coût total, part du temps, fournitures avec leur coût par prestation)."""
    labour = round_div(minutes * hour_value, 60)
    lines = []
    for supply in supplies:
        amount, label = int(supply.get("amount") or 0), str(supply.get("label") or "").strip()
        product_id = supply.get("product_id")
        if product_id:
            product = db.query(Product).filter(Product.id == product_id).first()
            if product is None:
                raise ValueError("Un produit utilisé est introuvable.")
            amount, label = int(product.purchase_price or 0), product.name
        if not label:
            raise ValueError("Donnez un nom à chaque fourniture.")
        uses = int(supply.get("uses") or 1)
        lines.append({"product_id": product_id or None, "label": label[:100], "amount": amount,
                      "uses": uses, "cost": round_div(amount, uses)})
    return labour + sum(line["cost"] for line in lines), labour, lines


def sheet_view(sheet: ServiceSheet) -> dict:
    return {
        "trade": sheet.trade, "duration_minutes": sheet.duration_minutes, "hour_value": sheet.hour_value,
        "labour_cost": sheet.labour_cost, "place": sheet.place, "price_from": sheet.price_from,
        "is_quote_line": sheet.is_quote_line, "supplies": sheet.supplies or [], "details": sheet.details or {},
    }


def settings_of(db: Session, shop_id: int, *, lock: bool = False) -> ServiceSettings:
    query = db.query(ServiceSettings).filter(ServiceSettings.shop_id == shop_id)
    found = (query.with_for_update() if lock else query).first()
    return found or ServiceSettings(shop_id=shop_id, hour_value=0, online_booking=True, **agenda_slots.DEFAULT_HOURS)


def location_of(db: Session, shop_id: int) -> ShopLocation | None:
    return db.query(ShopLocation).filter(ShopLocation.shop_id == shop_id).first()


def directions_url(place: ShopLocation | None) -> str | None:
    """Ouvre l'application de cartes du téléphone, sans service payant."""
    if place is None or place.latitude is None or place.longitude is None:
        return None
    return f"https://www.google.com/maps/dir/?api=1&destination={place.latitude:.6f},{place.longitude:.6f}"


def shop_now(db: Session, shop_id: int) -> datetime:
    name = db.query(Shop.business_timezone).filter(Shop.id == shop_id).scalar()
    try:
        tz = ZoneInfo(name or "Africa/Porto-Novo")
    except Exception:  # noqa: BLE001 - fuseau mal saisi : l'agenda reste utilisable
        tz = ZoneInfo("Africa/Porto-Novo")
    return datetime.now(tz).replace(tzinfo=None, microsecond=0)


def busy_between(db: Session, shop_id: int, since: datetime, until: datetime, *, ignore: int | None = None):
    rows = db.query(Appointment).filter(
        Appointment.shop_id == shop_id, Appointment.status.in_(agenda_slots.BUSY),
        # Un rendez-vous dure au plus une journée.
        Appointment.starts_at >= since - timedelta(days=1), Appointment.starts_at < until,
    )
    return [(a.starts_at, a.duration_minutes) for a in rows if a.id != ignore]


def is_free(db: Session, shop_id: int, start: datetime, minutes: int, *, ignore: int | None = None) -> bool:
    busy = busy_between(db, shop_id, start, start + timedelta(minutes=minutes), ignore=ignore)
    return agenda_slots.is_free(start, minutes, busy, settings_of(db, shop_id).capacity)


def digits(phone: str | None) -> str:
    return "".join(ch for ch in str(phone or "") if ch.isdigit())


def find_customer(db: Session, name: str, phone: str | None) -> Customer | None:
    wanted = digits(phone)
    if len(wanted) >= 8:
        # Les 8 derniers chiffres : « 01 90… » et « +229 01 90… » sont la même personne.
        for customer in db.query(Customer).filter(Customer.phone.isnot(None)):
            if digits(customer.phone)[-8:] == wanted[-8:]:
                return customer
    else:
        return db.query(Customer).filter(func.lower(Customer.name) == name.lower()).first()
    return None


def find_or_create_customer(db: Session, name: str, phone: str | None) -> Customer:
    customer = find_customer(db, name, phone)
    if customer is not None:
        return customer
    customer = Customer(name=name, phone=phone or None, debt=0, merchant_id=get_current_merchant(db))
    db.add(customer)
    db.flush()
    return customer


def keep_measures(db: Session, customer: Customer, person: str, values: dict, today: date) -> None:
    """Note des mesures dans la fiche. Un chiffre inchangé garde sa date ; ``None`` efface ; le reste ne bouge pas."""
    rows = db.query(CustomerMeasures).filter(CustomerMeasures.customer_id == customer.id).all()
    row = next((x for x in rows if x.person.lower() == person.lower()), None)
    kept = dict(row.values) if row else {}
    for key, value in values.items():
        if value is None:
            kept.pop(key, None)
        elif key not in kept or kept[key][0] != value:
            kept[key] = [value, today.isoformat()]
    if row is None and kept:
        db.add(CustomerMeasures(merchant_id=customer.merchant_id, customer_id=customer.id, person=person, values=kept))
    elif row is not None and not kept:
        db.delete(row)
    elif row is not None and kept != row.values:
        row.values = kept


def next_quote_number(db: Session, merchant_id: int) -> int:
    return int(db.query(func.max(Quote.number)).filter(Quote.merchant_id == merchant_id).scalar() or 0) + 1


def new_token() -> str:
    return secrets.token_urlsafe(24)


def quote_expired(quote: Quote, today: date) -> bool:
    return quote.status == "sent" and quote.valid_until is not None and quote.valid_until < today


def start_job(quote: Quote) -> None:
    """Commande acceptée d'un métier à délai : elle entre dans le suivi, avec la date demandée par le client."""
    stages = stages_of(quote.trade)
    if not stages or quote.stage is not None:
        return
    quote.stage, quote.stage_at = stages[0]["key"], datetime.utcnow()
    try:
        quote.due_date = date.fromisoformat(str((quote.details or {}).get("delivery_date") or ""))
    except ValueError:
        quote.due_date = None


_WEEK = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def long_day(day: date) -> str:
    return f"{_WEEK[day.weekday()]} {'1er' if day.day == 1 else day.day} {_MONTHS[day.month - 1]}"


def quote_line_product(db: Session, shop_id: int) -> Product:
    """Fiche cachée qui porte les lignes libres d'un devis dans la vente."""
    from app.services.shop_context_service import set_initial_shop_stock

    found = (db.query(Product).join(ServiceSheet, ServiceSheet.product_id == Product.id)
             .filter(ServiceSheet.is_quote_line.is_(True), ServiceSheet.merchant_id == get_current_merchant(db)).first())
    if found is not None:
        return found
    product = Product(merchant_id=get_current_merchant(db), name=QUOTE_LINE_NAME, unit="prestation", stock=0,
                      price=1, purchase_price=0, threshold=0)
    db.add(product)
    db.flush()
    set_initial_shop_stock(product, 0, db)
    db.add(ServiceSheet(merchant_id=product.merchant_id, product_id=product.id, trade="other_service",
                        duration_minutes=60, is_quote_line=True, supplies=[], details={}))
    db.flush()
    return product


def labour_value(db: Session, shop_id: int, since: date | None, until: date | None, tz: ZoneInfo) -> int:
    """Valeur du temps de travail comptée dans le coût des services vendus sur la période."""
    from app.models.sale import Sale
    from app.models.sale_item import SaleItem
    from app.models.shop_operation import ShopOperation
    from app.services.finance_time import bounds

    start, end = bounds(since, until, tz)
    query = (db.query(func.coalesce(func.sum(SaleItem.quantity * SaleItem.labour_cost_snapshot), 0))
             .join(Sale, Sale.id == SaleItem.sale_id)
             .join(ShopOperation, (ShopOperation.entity_id == Sale.id) & (ShopOperation.entity_type == "sale"))
             .filter(ShopOperation.shop_id == shop_id, Sale.status != "cancelled",
                     SaleItem.labour_cost_snapshot.isnot(None)))
    # Les ventes sont datées en UTC, sans fuseau.
    if start is not None:
        query = query.filter(Sale.created_at >= start.replace(tzinfo=None))
    if end is not None:
        query = query.filter(Sale.created_at < end.replace(tzinfo=None))
    return int(query.scalar() or 0)
