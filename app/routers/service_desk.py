"""Métiers de service dans la caisse : prestations, agenda, devis."""
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.category import Category
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.service_desk import Appointment, CustomerMeasures, Quote, QuoteFollower, ServiceSheet, ShopLocation
from app.rbac import current_has_permission, require_permission
from app.routers.products import _apply_shop_stock_view
from app.schemas.product import ProductRead
from app.services import push, service_desk as desk
from app.services.debt_reminder import whatsapp_number
from app.services.operation_currency import operation_currency
from app.services.shop_context_service import get_current_shop_id, set_initial_shop_stock
from app.services.trades import TRADES, clean_details, config_for, measure_fields, stages_of, trade_of

router = APIRouter(tags=["métiers de service"])

Place = Literal["shop", "home", "both"]
MONEY = 1_000_000_000


def _shop(db: Session) -> int:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(409, "Sélectionnez d’abord une boutique.")
    return shop_id


def _trade(db: Session) -> str | None:
    return trade_of(db.query(Merchant.business_type).filter(Merchant.id == get_current_merchant(db)).scalar())


def service_trade(db: Session = Depends(get_db)) -> str:
    """Agenda et devis : seulement pour les métiers de service (une supérette ne les voit pas)."""
    trade = _trade(db)
    if trade is None:
        raise HTTPException(403, "Réservé aux métiers de service. Choisissez votre métier dans les paramètres.")
    return trade


def _whatsapp(db: Session, phone: str | None) -> str | None:
    """Numéro international pour ouvrir WhatsApp, ou None."""
    if "merchant_country" not in db.info:
        db.info["merchant_country"] = db.query(Merchant.country_code).filter(Merchant.id == get_current_merchant(db)).scalar()
    return whatsapp_number(phone, db.info["merchant_country"] or "BJ")


def _details(values: dict | None, fields: list[dict]) -> dict:
    try:
        return clean_details(values, fields)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _name(value: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise HTTPException(422, "Écrivez un nom.")
    return text


# ---------- Métier et réglages ----------


class SettingsIn(BaseModel):
    hour_value: int = Field(ge=0, le=MONEY)
    open_days: list[int] = Field(max_length=7)
    opens_at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closes_at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    capacity: int = Field(ge=1, le=50)
    online_booking: bool = True

    @field_validator("open_days")
    @classmethod
    def _days(cls, value):
        if any(day not in range(1, 8) for day in value):
            raise ValueError("Jour inconnu")
        return sorted(set(value))


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


@router.get("/service-desk")
def service_desk(db: Session = Depends(get_db), _allowed: None = Depends(require_permission("product.read"))):
    shop_id = _shop(db)
    settings = desk.settings_of(db, shop_id)
    trade = _trade(db)
    return {
        "trade": trade,
        "is_service_trade": trade is not None,
        "trades": TRADES,
        "now": desk.shop_now(db, shop_id).isoformat(timespec="minutes"),
        "settings": {
            "hour_value": settings.hour_value, "open_days": [int(d) for d in settings.open_days],
            "opens_at": _clock(settings.opens_at), "closes_at": _clock(settings.closes_at),
            "capacity": settings.capacity, "online_booking": settings.online_booking,
        },
        "location": _location_view(desk.location_of(db, shop_id)),
    }


def _location_view(place: ShopLocation | None) -> dict | None:
    return place and {"latitude": place.latitude, "longitude": place.longitude, "landmark": place.landmark or "",
                      "is_public": place.is_public, "directions_url": desk.directions_url(place)}


class LocationIn(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    landmark: str = Field(default="", max_length=200)
    is_public: bool = False


@router.put("/service-desk/location")
def save_location(payload: LocationIn, db: Session = Depends(get_db),
                  _allowed: None = Depends(require_permission("settings.update"))):
    """Position et repère de la boutique active. Tout vider efface la position."""
    if (payload.latitude is None) != (payload.longitude is None):
        raise HTTPException(422, "Position incomplète.")
    shop_id = _shop(db)
    place, landmark = desk.location_of(db, shop_id), " ".join(payload.landmark.split())
    if payload.latitude is None and not landmark:
        if place:
            db.delete(place)
    else:
        place = place or ShopLocation(shop_id=shop_id)
        place.merchant_id = get_current_merchant(db)
        place.latitude = None if payload.latitude is None else round(payload.latitude, 6)
        place.longitude = None if payload.longitude is None else round(payload.longitude, 6)
        place.landmark, place.is_public = landmark or None, payload.is_public
        db.add(place)
    db.commit()
    return service_desk(db, None)


@router.put("/service-desk/settings")
def save_settings(payload: SettingsIn, db: Session = Depends(get_db),
                  _allowed: None = Depends(require_permission("settings.update"))):
    shop_id = _shop(db)
    opens, closes = _minutes(payload.opens_at), _minutes(payload.closes_at)
    if closes <= opens:
        raise HTTPException(422, "L’heure de fermeture doit être après l’ouverture.")
    settings = desk.settings_of(db, shop_id)
    settings.merchant_id = get_current_merchant(db)
    settings.hour_value, settings.capacity = payload.hour_value, payload.capacity
    settings.open_days = "".join(map(str, payload.open_days))
    settings.opens_at, settings.closes_at = opens, closes
    settings.online_booking = payload.online_booking
    db.add(settings)
    db.commit()
    return service_desk(db, None)


# ---------- Prestations ----------


class SupplyIn(BaseModel):
    product_id: int | None = None
    label: str = Field(default="", max_length=100)
    amount: int = Field(default=0, ge=0, le=MONEY)
    uses: int = Field(default=1, ge=1, le=100_000)


class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    category_id: int | None = None
    price: int = Field(gt=0, le=MONEY)
    price_from: bool = False
    duration_minutes: int = Field(ge=5, le=1440)
    hour_value: int = Field(ge=0, le=MONEY)
    place: Place = "shop"
    supplies: list[SupplyIn] = Field(default_factory=list, max_length=20)
    details: dict[str, Any] = Field(default_factory=dict)


def _write_service(db: Session, payload: ServiceIn, product: Product | None) -> Product:
    if not current_has_permission(db, "product.price"):
        raise HTTPException(403, "Seuls le propriétaire et le gérant fixent les prix.")
    shop_id, merchant_id = _shop(db), get_current_merchant(db)
    name = _name(payload.name)
    twin = db.query(Product).filter(func.lower(Product.name) == name.lower(), Product.merchant_id == merchant_id)
    if product is not None:
        twin = twin.filter(Product.id != product.id)
    if twin.first():
        raise HTTPException(409, "Ce nom existe déjà dans votre catalogue.")
    if payload.category_id is not None and not db.query(Category).filter(Category.id == payload.category_id).first():
        raise HTTPException(404, "Catégorie introuvable")
    if product is not None and any(s.product_id == product.id for s in payload.supplies):
        raise HTTPException(422, "Un service ne peut pas s’utiliser lui-même.")
    try:
        cost, labour, supplies = desk.cost_of(
            db, payload.duration_minutes, payload.hour_value, [s.model_dump() for s in payload.supplies])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if cost > MONEY:
        raise HTTPException(422, "Ce coût est trop élevé : vérifiez la valeur de l’heure.")

    created = product is None
    if created:
        product = Product(merchant_id=merchant_id, unit="prestation", stock=0, threshold=0)
        sheet = ServiceSheet(merchant_id=merchant_id)
    else:
        sheet = desk.sheet_of(db, product.id)
    product.name, product.category_id = name[:1].upper() + name[1:], payload.category_id
    product.price, product.purchase_price = payload.price, cost
    db.add(product)
    db.flush()
    if created:
        set_initial_shop_stock(product, 0, db)
    sheet.product_id = product.id
    sheet.duration_minutes, sheet.hour_value, sheet.labour_cost = payload.duration_minutes, payload.hour_value, labour
    sheet.place, sheet.price_from, sheet.supplies = payload.place, payload.price_from, supplies
    # La fiche suit le métier choisi aujourd'hui ; ce qui était noté pour l'ancien reste, au cas où l'on y revient.
    sheet.trade = _trade(db)
    fields = config_for(sheet.trade)["service_fields"]
    kept = {key: value for key, value in (sheet.details or {}).items() if key not in {f["key"] for f in fields}}
    sheet.details = {**kept, **_details(payload.details, fields)}
    db.add(sheet)

    # La valeur de l'heure sert de point de départ à la prochaine fiche.
    settings = desk.settings_of(db, shop_id)
    if payload.hour_value and not settings.hour_value:
        settings.merchant_id, settings.hour_value = merchant_id, payload.hour_value
        db.add(settings)
    db.commit()
    db.refresh(product)
    return _apply_shop_stock_view([product], db)[0]


@router.post("/services", response_model=ProductRead, dependencies=[Depends(service_trade)])
def create_service(payload: ServiceIn, db: Session = Depends(get_db),
                   _allowed: None = Depends(require_permission("product.create"))):
    return _write_service(db, payload, None)


@router.put("/services/{product_id}", response_model=ProductRead, dependencies=[Depends(service_trade)])
def update_service(product_id: int, payload: ServiceIn, db: Session = Depends(get_db),
                   _allowed: None = Depends(require_permission("product.update"))):
    product = db.query(Product).filter(Product.id == product_id).first()
    sheet = desk.sheet_of(db, product_id) if product else None
    if sheet is None or sheet.is_quote_line:
        raise HTTPException(404, "Service introuvable")
    return _write_service(db, payload, product)


# ---------- Agenda ----------


class AppointmentIn(BaseModel):
    kind: str = Field(default="Rendez-vous", min_length=1, max_length=40)
    product_id: int | None = None
    quote_id: int | None = None
    customer_name: str = Field(min_length=1, max_length=100)
    customer_phone: str | None = Field(default=None, max_length=30)
    starts_at: datetime
    duration_minutes: int = Field(ge=5, le=1440)
    place: Literal["shop", "home"] = "shop"
    address: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=500)
    # Garder ce rendez-vous même s'il chevauche les autres.
    force: bool = False

    @field_validator("starts_at")
    @classmethod
    def _local(cls, value: datetime) -> datetime:
        if value.tzinfo is not None:
            raise ValueError("Heure de la boutique attendue, sans fuseau")
        return value.replace(second=0, microsecond=0)


class AppointmentStatus(BaseModel):
    status: Literal["confirmed", "done", "cancelled", "missed"]


def _appointment_view(a: Appointment, names: dict[int, str], whatsapp: str | None) -> dict:
    return {
        "id": a.id, "kind": a.kind, "product_id": a.product_id, "service_name": names.get(a.product_id),
        "quote_id": a.quote_id, "customer_id": a.customer_id, "customer_name": a.customer_name,
        "customer_phone": a.customer_phone, "whatsapp": whatsapp, "starts_at": a.starts_at.isoformat(timespec="minutes"),
        "duration_minutes": a.duration_minutes, "place": a.place, "address": a.address, "notes": a.notes,
        "status": a.status, "source": a.source,
    }


def _views(db: Session, rows: list[Appointment]) -> list[dict]:
    ids = {a.product_id for a in rows if a.product_id}
    names = dict(db.query(Product.id, Product.name).filter(Product.id.in_(ids)).all()) if ids else {}
    return [_appointment_view(a, names, _whatsapp(db, a.customer_phone)) for a in rows]


@router.get("/agenda", dependencies=[Depends(service_trade)])
def agenda(since: date, until: date, db: Session = Depends(get_db),
           _allowed: None = Depends(require_permission("sale.create"))):
    if not 0 <= (until - since).days <= 62:
        raise HTTPException(422, "Période invalide")
    shop_id = _shop(db)
    start = datetime.combine(since, datetime.min.time())
    end = datetime.combine(until + timedelta(days=1), datetime.min.time())
    rows = (db.query(Appointment).filter(Appointment.shop_id == shop_id, Appointment.starts_at >= start,
                                         Appointment.starts_at < end)
            .order_by(Appointment.starts_at, Appointment.id).all())
    now = desk.shop_now(db, shop_id)
    waiting = (db.query(Appointment).filter(Appointment.shop_id == shop_id, Appointment.status == "requested",
                                            Appointment.starts_at >= now)
               .order_by(Appointment.starts_at).limit(50).all())
    return {"now": now.isoformat(timespec="minutes"), "items": _views(db, rows), "requests": _views(db, waiting)}


def _save_appointment(db: Session, payload: AppointmentIn, found: Appointment | None) -> dict:
    shop_id, merchant_id = _shop(db), get_current_merchant(db)
    if payload.product_id is not None and not db.query(Product.id).filter(Product.id == payload.product_id).first():
        raise HTTPException(404, "Service introuvable")
    if payload.quote_id is not None and not db.query(Quote.id).filter(Quote.id == payload.quote_id).first():
        raise HTTPException(404, "Devis introuvable")
    same_time = (found is not None and found.starts_at == payload.starts_at
                 and found.duration_minutes == payload.duration_minutes)
    if not payload.force and not same_time and not desk.is_free(
            db, shop_id, payload.starts_at, payload.duration_minutes, ignore=found.id if found else None):
        raise HTTPException(409, "Il y a déjà un rendez-vous à cette heure.")
    row = found or Appointment(merchant_id=merchant_id, shop_id=shop_id, source="shop", status="confirmed")
    for key in ("kind", "product_id", "quote_id", "starts_at", "duration_minutes", "place"):
        setattr(row, key, getattr(payload, key))
    row.customer_name = _name(payload.customer_name)
    for key in ("customer_phone", "address", "notes"):
        setattr(row, key, (getattr(payload, key) or "").strip() or None)
    db.add(row)
    db.commit()
    return _views(db, [row])[0]


def _appointment(db: Session, appointment_id: int) -> Appointment:
    row = db.query(Appointment).filter(Appointment.id == appointment_id, Appointment.shop_id == _shop(db)).first()
    if row is None:
        raise HTTPException(404, "Rendez-vous introuvable")
    return row


@router.post("/agenda", dependencies=[Depends(service_trade)])
def create_appointment(payload: AppointmentIn, db: Session = Depends(get_db),
                       _allowed: None = Depends(require_permission("sale.create"))):
    return _save_appointment(db, payload, None)


@router.put("/agenda/{appointment_id}", dependencies=[Depends(service_trade)])
def update_appointment(appointment_id: int, payload: AppointmentIn, db: Session = Depends(get_db),
                       _allowed: None = Depends(require_permission("sale.create"))):
    return _save_appointment(db, payload, _appointment(db, appointment_id))


@router.post("/agenda/{appointment_id}/status", dependencies=[Depends(service_trade)])
def appointment_status(appointment_id: int, payload: AppointmentStatus, db: Session = Depends(get_db),
                       _allowed: None = Depends(require_permission("sale.create"))):
    row = _appointment(db, appointment_id)
    row.status = payload.status
    db.commit()
    return _views(db, [row])[0]


# ---------- Devis ----------


class QuoteLineIn(BaseModel):
    product_id: int | None = None
    label: str = Field(default="", max_length=150)
    quantity: int = Field(default=1, ge=1, le=100_000)
    unit_price: int = Field(ge=1, le=MONEY)
    # Ce que la ligne coûte au commerçant ; le client ne le voit jamais.
    unit_cost: int = Field(default=0, ge=0, le=MONEY)


class QuoteIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=100)
    customer_phone: str | None = Field(default=None, max_length=30)
    details: dict[str, Any] = Field(default_factory=dict)
    items: list[QuoteLineIn] = Field(default_factory=list, max_length=50)
    deposit_amount: int = Field(default=0, ge=0, le=MONEY)
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


class QuoteDecision(BaseModel):
    status: Literal["draft", "sent", "accepted", "refused"]


class QuoteSale(BaseModel):
    paid_amount: int = Field(ge=0, le=MONEY)
    payment_channel: str = "cash"
    due_date: date | None = None


QUOTE_RIGHT = "sale.price_override"
# Un devis accepté ou refusé ne se réécrit pas : le client a répondu à ce qu'il a lu.
EDITABLE = ("requested", "draft", "sent")


def _quote_view(db: Session, q: Quote, today: date) -> dict:
    return {
        "id": q.id, "number": q.number, "trade": q.trade, "customer_id": q.customer_id,
        "customer_name": q.customer_name, "customer_phone": q.customer_phone, "whatsapp": _whatsapp(db, q.customer_phone), "details": q.details or {},
        "items": q.items or [], "total_amount": q.total_amount, "deposit_amount": q.deposit_amount,
        "currency_code": q.currency_code, "status": q.status, "expired": desk.quote_expired(q, today),
        "valid_until": q.valid_until.isoformat() if q.valid_until else None, "notes": q.notes, "source": q.source,
        "public_path": f"/devis/{q.public_token}", "sale_id": q.sale_id,
        "stage": q.stage, "due_date": q.due_date.isoformat() if q.due_date else None,
        "created_at": q.created_at.isoformat() if q.created_at else None,
    }


def _quote(db: Session, quote_id: int, *, lock: bool = False) -> Quote:
    query = db.query(Quote).filter(Quote.id == quote_id, Quote.shop_id == _shop(db))
    row = (query.with_for_update() if lock else query).first()
    if row is None:
        raise HTTPException(404, "Devis introuvable")
    return row


def _today(db: Session) -> date:
    return desk.shop_now(db, _shop(db)).date()


def _fill_quote(db: Session, quote: Quote, payload: QuoteIn) -> None:
    items, total = [], 0
    for line in payload.items:
        label, cost = " ".join(line.label.split()), line.unit_cost
        if line.product_id is not None:
            product = db.query(Product).filter(Product.id == line.product_id).first()
            if product is None:
                raise HTTPException(404, "Un article du devis est introuvable.")
            label, cost = label or product.name, int(product.purchase_price or 0)
        if not label:
            raise HTTPException(422, "Écrivez ce que contient chaque ligne du devis.")
        items.append({"product_id": line.product_id, "label": label, "quantity": line.quantity,
                      "unit_price": line.unit_price, "unit_cost": cost})
        total += line.quantity * line.unit_price
    if total > 2_000_000_000:
        raise HTTPException(422, "Le total de ce devis est trop élevé.")
    if payload.deposit_amount > total:
        raise HTTPException(422, "L’acompte ne peut pas dépasser le total.")
    if payload.valid_until is not None and payload.valid_until < _today(db):
        raise HTTPException(422, "La date de validité est déjà passée.")
    before, name = quote.details or {}, _name(payload.customer_name)
    if (quote.customer_name or "").lower() != name.lower():
        before = {}
    quote.customer_name = name
    quote.customer_phone = (payload.customer_phone or "").strip() or None
    quote.details = _details(payload.details, config_for(quote.trade)["quote_fields"])
    quote.items, quote.total_amount, quote.deposit_amount = items, total, payload.deposit_amount
    quote.valid_until, quote.notes = payload.valid_until, (payload.notes or "").strip() or None
    # Seulement ce qui vient d'être noté : rouvrir un vieux devis ne ramène pas d'anciennes mesures dans la fiche.
    taken = {f["key"]: quote.details[f["key"]] for f in measure_fields(quote.trade)
             if quote.details.get(f["key"]) and quote.details[f["key"]] != before.get(f["key"])}
    if taken:
        desk.keep_measures(db, desk.find_or_create_customer(db, name, quote.customer_phone), name, taken, _today(db))


@router.get("/quotes", dependencies=[Depends(service_trade)])
def list_quotes(status: str | None = Query(default=None, max_length=20), db: Session = Depends(get_db),
                _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    query = db.query(Quote).filter(Quote.shop_id == _shop(db))
    if status:
        query = query.filter(Quote.status == status)
    today = _today(db)
    return [_quote_view(db, q, today) for q in query.order_by(Quote.id.desc()).limit(200)]


@router.post("/quotes", dependencies=[Depends(service_trade)])
def create_quote(payload: QuoteIn, db: Session = Depends(get_db),
                 _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    shop_id, merchant_id = _shop(db), get_current_merchant(db)
    if not payload.items:
        raise HTTPException(422, "Ajoutez au moins une ligne au devis.")
    trade = _trade(db)
    for attempt in range(3):
        quote = Quote(merchant_id=merchant_id, shop_id=shop_id, trade=trade, status="draft", source="shop",
                      number=desk.next_quote_number(db, merchant_id), public_token=desk.new_token(),
                      currency_code=operation_currency(db))
        _fill_quote(db, quote, payload)
        db.add(quote)
        try:
            db.commit()
            return _quote_view(db, quote, _today(db))
        except IntegrityError:  # deux devis au même instant : on prend le numéro suivant
            db.rollback()
            if attempt == 2:
                raise
    raise HTTPException(500, "Devis non enregistré")


@router.put("/quotes/{quote_id}", dependencies=[Depends(service_trade)])
def update_quote(quote_id: int, payload: QuoteIn, db: Session = Depends(get_db),
                 _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    quote = _quote(db, quote_id, lock=True)
    if quote.status not in EDITABLE:
        raise HTTPException(409, "Ce devis a déjà reçu une réponse : faites-en un nouveau.")
    if not payload.items:
        raise HTTPException(422, "Ajoutez au moins une ligne au devis.")
    _fill_quote(db, quote, payload)
    # Modifié après l'envoi : à renvoyer pour que le client voie qu'il a changé.
    quote.status = "draft"
    db.commit()
    return _quote_view(db, quote, _today(db))


@router.post("/quotes/{quote_id}/status", dependencies=[Depends(service_trade)])
def quote_status(quote_id: int, payload: QuoteDecision, db: Session = Depends(get_db),
                 _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    quote = _quote(db, quote_id, lock=True)
    if quote.status == "sold":
        raise HTTPException(409, "Ce devis est déjà devenu une vente.")
    if payload.status in ("sent", "accepted") and not quote.items:
        raise HTTPException(409, "Ajoutez d’abord vos prix à ce devis.")
    quote.status = payload.status
    quote.decided_at = datetime.utcnow() if payload.status in ("accepted", "refused") else None
    if payload.status == "accepted":
        desk.start_job(quote)
    else:
        quote.stage = quote.stage_at = quote.due_date = None
    db.commit()
    return _quote_view(db, quote, _today(db))


# ---------- Mesures gardées dans la fiche du client ----------


class MeasuresIn(BaseModel):
    customer_id: int
    person: str = Field(max_length=100)
    values: dict[str, float | None] = Field(max_length=30)


def _measures_view(db: Session, customer: Customer | None, trade: str, person: str = "") -> dict:
    if customer is None:
        return {"customer_id": None, "people": []}
    fields = measure_fields(trade)
    rows = db.query(CustomerMeasures).filter(CustomerMeasures.customer_id == customer.id).order_by(CustomerMeasures.updated_at.desc()).all()
    people = [{"person": row.person, "values": [{"key": f["key"], "label": f["label"], "value": row.values[f["key"]][0], "on": row.values[f["key"]][1]}
                                                for f in fields if f["key"] in row.values]} for row in rows]
    people = [p for p in people if p["values"]]
    people.sort(key=lambda p: p["person"].lower() != person.lower())
    return {"customer_id": customer.id, "customer_name": customer.name, "people": people}


@router.get("/measures")
def read_measures(customer_id: int | None = None, name: str = Query(default="", max_length=100), phone: str = Query(default="", max_length=30),
                  db: Session = Depends(get_db), trade: str = Depends(service_trade), _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    """Par fiche, ou par le nom et le téléphone tapés dans une commande (la personne du même nom d'abord)."""
    name = " ".join(name.split())
    if customer_id is not None:
        customer = db.query(Customer).filter(Customer.id == customer_id).first()
    else:
        customer = desk.find_customer(db, name, phone) if name or phone else None
    return _measures_view(db, customer, trade, name)


@router.put("/measures")
def save_measures(payload: MeasuresIn, db: Session = Depends(get_db), trade: str = Depends(service_trade),
                  _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    """Corrige la fiche. Les commandes déjà enregistrées gardent les mesures avec lesquelles elles ont été faites."""
    customer = db.query(Customer).filter(Customer.id == payload.customer_id).with_for_update().first()
    if customer is None:
        raise HTTPException(404, "Client introuvable.")
    fields = measure_fields(trade)
    values = _details(payload.values, fields)
    if any(not 0 < value <= 300 for value in values.values()):
        raise HTTPException(422, "Une mesure doit être comprise entre 1 et 300 cm.")
    asked = {f["key"]: values.get(f["key"]) for f in fields if f["key"] in payload.values}
    desk.keep_measures(db, customer, _name(payload.person), asked, _today(db))
    db.commit()
    return _measures_view(db, customer, trade)


# ---------- Livraisons (métiers à délai) ----------


class Progress(BaseModel):
    stage: str | None = Field(default=None, max_length=20)
    due_date: date | None = None


def _job_views(db: Session, rows: list[Quote]) -> list[dict]:
    """Ce qu'il reste à payer vient de la vente si l'acompte est encaissé, sinon du devis."""
    today, ids = _today(db), [q.sale_id for q in rows if q.sale_id]
    sales = {s.id: s for s in db.query(Sale).filter(Sale.id.in_(ids))} if ids else {}
    followed = {row[0] for row in db.query(QuoteFollower.quote_id).filter(QuoteFollower.quote_id.in_([q.id for q in rows]))} if rows else set()
    views = []
    for q in rows:
        sale = sales.get(q.sale_id)
        if sale is not None and sale.status == "cancelled":
            continue
        views.append({**_quote_view(db, q, today), "remaining_amount": sale.remaining_amount if sale else q.total_amount,
                      "client_follows": q.id in followed})
    return views


@router.get("/quotes/deliveries", dependencies=[Depends(service_trade)])
def deliveries(db: Session = Depends(get_db), _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    rows = (db.query(Quote).filter(Quote.shop_id == _shop(db), Quote.stage.isnot(None), Quote.stage != "delivered",
                                   Quote.status.in_(("accepted", "sold")))
            .order_by(Quote.due_date.is_(None), Quote.due_date, Quote.id).limit(300).all())
    return {"today": _today(db).isoformat(), "items": _job_views(db, rows)}


@router.post("/quotes/{quote_id}/progress", dependencies=[Depends(service_trade)])
def quote_progress(quote_id: int, payload: Progress, db: Session = Depends(get_db),
                   _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    """Change l'étape ou la date promise. Le client qui suit sa commande est prévenu quand elle avance."""
    quote = _quote(db, quote_id, lock=True)
    stages = stages_of(quote.trade)
    keys = [s["key"] for s in stages]
    if quote.stage is None or quote.status not in ("accepted", "sold"):
        raise HTTPException(409, "Cette commande n’est pas en cours.")
    if payload.stage is not None and payload.stage not in keys:
        raise HTTPException(422, "Étape inconnue.")
    news = None
    if "due_date" in payload.model_fields_set and payload.due_date != quote.due_date:
        quote.due_date = payload.due_date
        if payload.due_date:
            news = f"Nouvelle date prévue : {desk.long_day(payload.due_date)}."
    if payload.stage is not None and payload.stage != quote.stage:
        # Revenir en arrière corrige une erreur : le client n'est pas dérangé.
        if keys.index(payload.stage) > keys.index(quote.stage):
            news = stages[keys.index(payload.stage)]["client"]
        quote.stage, quote.stage_at = payload.stage, datetime.utcnow()
    db.commit()
    view = (_job_views(db, [quote]) or [_quote_view(db, quote, _today(db))])[0]
    if news and view.get("client_follows"):
        name = db.query(Merchant.shop_name).filter(Merchant.id == quote.merchant_id).scalar()
        push.notify_followers(quote.id, {"title": name or "Votre commande", "body": news,
                                         "url": view["public_path"], "tag": f"commande-{quote.id}"})
    return view


@router.post("/quotes/{quote_id}/sale", dependencies=[Depends(service_trade)])
def quote_to_sale(quote_id: int, payload: QuoteSale, db: Session = Depends(get_db),
                  _allowed: None = Depends(require_permission(QUOTE_RIGHT))):
    from app.routers.sales import create_sale
    from app.schemas.sale import SaleCreate, SaleItemCreate

    shop_id = _shop(db)
    quote = _quote(db, quote_id, lock=True)
    if quote.status == "sold":
        raise HTTPException(409, "Ce devis est déjà devenu une vente.")
    if quote.status == "refused":
        raise HTTPException(409, "Ce devis a été refusé.")
    if not quote.items:
        raise HTTPException(409, "Ajoutez d’abord vos prix à ce devis.")
    if payload.paid_amount > quote.total_amount:
        raise HTTPException(422, "Le montant reçu dépasse le total du devis.")
    customer = desk.find_or_create_customer(db, quote.customer_name, quote.customer_phone)
    lines = [SaleItemCreate(
        product_id=line["product_id"] or desk.quote_line_product(db, shop_id).id, quantity=line["quantity"],
        unit_price=line["unit_price"], price_reason=f"Devis n° {quote.number}",
    ) for line in quote.items]
    # Même transaction que la vente : un devis ne peut pas être vendu deux fois.
    quote.status, quote.customer_id = "sold", customer.id
    quote.decided_at = quote.decided_at or datetime.utcnow()
    desk.start_job(quote)
    sale = create_sale(SaleCreate(customer_id=customer.id, items=lines, paid_amount=payload.paid_amount,
                                  payment_channel=payload.payment_channel, due_date=payload.due_date), db, None)
    quote = _quote(db, quote_id)
    quote.sale_id = sale.id
    # Les lignes libres gardent le coût écrit dans le devis.
    sold = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).order_by(SaleItem.id).all()
    for item, line in zip(sold, quote.items):
        if line["product_id"] is None:
            item.unit_cost_snapshot = int(line["unit_cost"])
    db.commit()
    return {"quote": _quote_view(db, quote, _today(db)), "sale_id": sale.id, "sale_number": sale.sale_number}
