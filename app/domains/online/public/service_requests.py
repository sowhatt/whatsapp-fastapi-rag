"""Demandes faites sur la page d'une prestation : rendez-vous sur un créneau libre, ou devis.

Les deux arrivent dans le Shop (« Plus » › Agenda, « Plus » › Devis) ; le commerçant confirme ou répond.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domains.core.public import service_desk as desk
from app.domains.online.internal import gallery
from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.stock_policy import resolve_stock_policy
from app.domains.online.internal.store_service import get_public_store
from app.domains.online.public.phone import normalize_customer_phone
from app.models.product import Product
from app.models.shop import Shop
from app.services import agenda_slots
from app.services.trades import clean_details, config_for, readable_details
from app.shared.events import DomainEvent, NotificationEvents
from app.shared.notifications.worker import whatsapp_handoff_url
from app.shared.outbox import enqueue_domain_event
from app.shared.tenancy.rls import apply_rls_context

DAYS_AHEAD = 21
FIRST_VISIT_MINUTES = 60
MAX_WAITING_PER_PHONE = 3
MAX_PER_HOUR = 20  # par boutique : un agenda ne se remplit pas d'un coup de fausses demandes
_DAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
_MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


class SlotTaken(ValueError):
    """Le créneau vient d'être pris : le client doit en choisir un autre."""


def day_label(day) -> str:
    return f"{_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"


def duration_label(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    return f"{rest} min" if not hours else f"{hours} h" + (f" {rest:02d}" if rest else "")


def first_appointment(info: desk.ServiceInfo) -> tuple[str, int]:
    """Couture et plomberie commencent par une visite courte ; ailleurs on réserve la prestation entière."""
    kinds = config_for(info.trade)["appointments"]
    return kinds[0], min(info.minutes, FIRST_VISIT_MINUTES) if len(kinds) > 1 else info.minutes


def service_payload(*, info: desk.ServiceInfo, merchant_id: int, db: Session) -> dict[str, Any]:
    """Ce que la page montre : durée, lieu, et ce que le client peut demander."""
    config = config_for(info.trade)
    kind, minutes = first_appointment(info)
    # Un commerce qui n'est pas (ou plus) un métier de service n'a ni agenda ni devis.
    trade = desk.merchant_trade(merchant_id=merchant_id, db=db)
    shop_id = resolve_stock_policy(merchant_id=merchant_id, product_id=None, db=db).shop_id if trade else None
    return {
        "duration_minutes": info.minutes,
        "duration": duration_label(info.minutes),
        "place": info.place,
        "place_label": config["places"][info.place] if info.place != "both"
        else f"{config['places']['shop']} ou {config['places']['home'][0].lower()}{config['places']['home'][1:]}",
        "places": config["places"],
        "price_from": info.price_from,
        "details": readable_details(info.details, config["service_fields"]),
        "booking": bool(shop_id and desk.agenda_settings(shop_id=shop_id, db=db)["online_booking"]),
        "appointment_kind": kind,
        "appointment_duration": duration_label(minutes),
        "quote": shop_id is not None,
        "quote_fields": [f for f in config["quote_fields"] if f.get("online")],
    }


_WEEK = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")


def _clock(minutes: int) -> str:
    return f"{minutes // 60} h" + (f" {minutes % 60:02d}" if minutes % 60 else "")


def hours_text(hours: dict) -> str:
    """« Lundi au samedi, 9 h à 19 h » ; des jours qui ne se suivent pas sont cités un par un."""
    days = [int(d) - 1 for d in sorted(set(hours["open_days"])) if d in "1234567"]
    if not days:
        return ""
    if len(days) == 7:
        names = "Tous les jours"
    elif len(days) > 2 and days[-1] - days[0] == len(days) - 1:
        names = f"{_WEEK[days[0]]} au {_WEEK[days[-1]].lower()}"
    else:
        names = ", ".join([_WEEK[days[0]], *(_WEEK[d].lower() for d in days[1:])])
    return f"{names}, {_clock(hours['opens_at'])} à {_clock(hours['closes_at'])}"


def store_service(*, merchant_id: int, db: Session) -> dict[str, Any] | None:
    """Ce que toute la boutique partage quand c'est un métier de service ; None pour un commerce de marchandises."""
    trade = desk.merchant_trade(merchant_id=merchant_id, db=db)
    if trade is None:
        return None
    shop_id = resolve_stock_policy(merchant_id=merchant_id, product_id=None, db=db).shop_id
    ready = shop_id is not None and desk.tables_ready(db)
    # Sans horaires enregistrés, l'agenda en suppose : on ne les publie pas comme s'ils étaient ceux du commerçant.
    hours = desk.saved_hours(shop_id=shop_id, db=db) if ready else None
    return {"trade": trade, "places": config_for(trade)["places"], "hours": hours,
            "location": desk.public_location(shop_id=shop_id, db=db) if ready else None, "hours_text": hours_text(hours) if hours else "",
            "models": gallery.list_items(merchant_id=merchant_id, db=db),
            "booking": bool(ready and desk.agenda_settings(shop_id=shop_id, db=db)["online_booking"])}


def _load(slug: str, product_id: int, db: Session):
    store = get_public_store(slug=slug, db=db)
    if store is None:
        return None
    apply_rls_context(db, merchant_id=store.merchant_id, bypass=False)
    product = (
        db.query(Product)
        .join(OnlineProductPublication, OnlineProductPublication.product_id == Product.id)
        .filter(Product.id == product_id, Product.merchant_id == store.merchant_id,
                OnlineProductPublication.merchant_id == store.merchant_id,
                OnlineProductPublication.is_published.is_(True), OnlineProductPublication.is_active.is_(True))
        .first())
    info = desk.services_of(merchant_id=store.merchant_id, db=db, product_id=product_id).get(product_id)
    if product is None or info is None or info.is_quote_line:
        return None
    if desk.merchant_trade(merchant_id=store.merchant_id, db=db) is None:
        raise ValueError("Cette boutique ne prend pas de demande en ligne.")
    shop_id = resolve_stock_policy(merchant_id=store.merchant_id, product_id=None, db=db).shop_id
    if shop_id is None:
        raise ValueError("Cette boutique ne prend pas de demande en ligne pour le moment.")
    return store, product, info, shop_id


def _open_agenda(shop_id: int, db: Session) -> dict:
    found = desk.agenda_settings(shop_id=shop_id, db=db)
    if not found.pop("online_booking"):
        raise ValueError("Cette boutique ne prend pas de rendez-vous en ligne.")
    return found


def read_free_days(*, slug: str, product_id: int, db: Session) -> dict[str, Any] | None:
    loaded = _load(slug, product_id, db)
    if loaded is None:
        return None
    _, _, info, shop_id = loaded
    hours = _open_agenda(shop_id, db)
    kind, minutes = first_appointment(info)
    now = desk.shop_now(shop_id=shop_id, db=db)
    today = now.date()
    midnight = datetime.combine(today, datetime.min.time())
    busy = desk.busy_between(shop_id=shop_id, since=midnight, until=midnight + timedelta(days=DAYS_AHEAD + 2), db=db)
    days = []
    for offset in range(DAYS_AHEAD):
        day = today + timedelta(days=offset)
        slots = agenda_slots.free_slots(day, minutes, busy, now=now, **hours)
        if slots:
            label = {0: "Aujourd’hui", 1: "Demain"}.get(offset, day_label(day))
            days.append({"date": day.isoformat(), "label": label, "slots": slots})
    return {"kind": kind, "duration_minutes": minutes, "days": days}


def _text(value: Any, limit: int) -> str | None:
    return " ".join(str(value or "").split())[:limit] or None


def _with_model(model: str | None, notes: str | None) -> str | None:
    """Le modèle choisi sur la page passe en tête de la note que lit le commerçant dans le Shop."""
    return " ".join(x for x in (f"Modèle choisi : « {model} »." if model else None, _text(notes, 500)) if x)[:500] or None


def _model_words(model: str | None) -> str:
    return f", modèle « {model} »" if model else ""


def _person(store, name: str, phone: str) -> tuple[str, str]:
    clean = _text(name, 100)
    if not clean:
        raise ValueError("Écrivez votre nom.")
    return clean, normalize_customer_phone(phone, country_code=store.country_code or "BJ")


def _chat(store, message: str) -> str | None:
    if not store.contact_whatsapp:
        return None
    try:
        return whatsapp_handoff_url(recipient=store.contact_whatsapp, message=message)
    except ValueError:
        return None


def _tell_merchant(db: Session, store, *, aggregate: str, row_id: int, title: str, message: str) -> None:
    enqueue_domain_event(db, DomainEvent(
        event_type=NotificationEvents.REQUESTED, merchant_id=store.merchant_id, aggregate_type=aggregate,
        aggregate_id=str(row_id),
        data={"channel": "in_app", "recipient_role": "merchant", "recipient": None, "template": f"service_{aggregate}",
              "title": title, "message": message, "action_url": None, "context": {}}))


def _hold_shop(db: Session, shop_id: int) -> None:
    """Une seule demande à la fois par boutique : deux clients ne prennent pas le même créneau."""
    db.query(Shop.id).filter(Shop.id == shop_id).with_for_update().one()


def _refuse_flood(db: Session, rows, shop_id: int) -> None:
    c = rows.c
    recent = db.execute(select(func.count()).select_from(rows).where(
        c.shop_id == shop_id, c.source == "online", c.created_at >= datetime.utcnow() - timedelta(hours=1))).scalar()
    if recent >= MAX_PER_HOUR:
        raise ValueError("Beaucoup de demandes arrivent en ce moment. Réessayez plus tard ou écrivez à la boutique.")


def request_appointment(*, slug: str, product_id: int, starts_at: datetime, customer_name: str, customer_phone: str,
                        db: Session, place: str | None = None, address: str | None = None,
                        notes: str | None = None, model_id: int | None = None) -> dict[str, Any] | None:
    loaded = _load(slug, product_id, db)
    if loaded is None:
        return None
    store, product, info, shop_id = loaded
    hours = _open_agenda(shop_id, db)
    name, phone = _person(store, customer_name, customer_phone)
    where = info.place if info.place != "both" else place
    if where not in ("shop", "home"):
        raise ValueError("Choisissez le lieu du rendez-vous.")
    address = _text(address, 255) if where == "home" else None
    if where == "home" and not address:
        raise ValueError("Écrivez l’adresse où venir.")
    model = gallery.title_of(merchant_id=store.merchant_id, item_id=model_id, db=db)
    notes = _with_model(model, notes)
    kind, minutes = first_appointment(info)
    starts_at = starts_at.replace(tzinfo=None, second=0, microsecond=0)

    _hold_shop(db, shop_id)
    c = desk.appointments.c
    now = desk.shop_now(shop_id=shop_id, db=db)
    waiting = db.execute(select(c.product_id, c.starts_at).where(
        c.shop_id == shop_id, c.customer_phone == phone, c.source == "online",
        c.status == "requested", c.starts_at >= now)).all()
    result = {
        "kind": kind, "service": product.name, "starts_at": starts_at.isoformat(timespec="minutes"),
        "when": f"{day_label(starts_at.date())} à {starts_at:%H:%M}", "model": model,
        "merchant_whatsapp_url": _chat(store, f"Bonjour, j’ai demandé un rendez-vous pour « {product.name} » "
                                       f"le {day_label(starts_at.date())} à {starts_at:%H:%M}{_model_words(model)}, au nom de {name}."),
    }
    if any(row[0] == product_id and row[1] == starts_at for row in waiting):
        return result  # même demande renvoyée après une coupure du réseau
    if len(waiting) >= MAX_WAITING_PER_PHONE:
        raise ValueError("Vous avez déjà plusieurs demandes en attente. La boutique doit d’abord y répondre.")
    _refuse_flood(db, desk.appointments, shop_id)
    if not now.date() <= starts_at.date() < now.date() + timedelta(days=DAYS_AHEAD):
        raise SlotTaken("Ce créneau n’est plus proposé. Choisissez-en un autre.")
    busy = desk.busy_between(shop_id=shop_id, since=starts_at, until=starts_at + timedelta(minutes=minutes), db=db)
    if starts_at.strftime("%H:%M") not in agenda_slots.free_slots(starts_at.date(), minutes, busy, now=now, **hours):
        raise SlotTaken("Ce créneau vient d’être pris. Choisissez-en un autre.")
    row_id = db.execute(insert(desk.appointments).values(
        merchant_id=store.merchant_id, shop_id=shop_id, kind=kind, product_id=product_id, customer_name=name,
        customer_phone=phone, starts_at=starts_at, duration_minutes=minutes, place=where, address=address,
        notes=_text(notes, 500), status="requested", source="online", created_at=datetime.utcnow(),
    ).returning(c.id)).scalar_one()
    _tell_merchant(db, store, aggregate="appointment", row_id=row_id, title="Demande de rendez-vous",
                   message=f"{name} demande « {product.name} » le {result['when']}{_model_words(model)}. "
                           "À confirmer dans Whatzabi Shop : Plus, puis Agenda.")
    db.commit()
    return result


def request_quote(*, slug: str, product_id: int, customer_name: str, customer_phone: str, details: dict[str, Any],
                  db: Session, notes: str | None = None, model_id: int | None = None) -> dict[str, Any] | None:
    loaded = _load(slug, product_id, db)
    if loaded is None:
        return None
    store, product, info, shop_id = loaded
    name, phone = _person(store, customer_name, customer_phone)
    fields = [f for f in config_for(info.trade)["quote_fields"] if f.get("online")]
    details = clean_details(details, fields)
    model = gallery.title_of(merchant_id=store.merchant_id, item_id=model_id, db=db)
    notes = _with_model(model, notes)
    if not details and not notes:
        raise ValueError("Décrivez en quelques mots ce que vous voulez.")
    notes = f"Demande en ligne : {product.name}." + (f" {notes}" if notes else "")
    result = {"service": product.name, "model": model, "merchant_whatsapp_url": _chat(
        store, f"Bonjour, j’ai demandé un devis pour « {product.name} »{_model_words(model)}, au nom de {name}.")}

    c = desk.quotes.c
    for attempt in range(3):
        _hold_shop(db, shop_id)
        same = db.execute(select(c.details, c.notes).where(
            c.shop_id == shop_id, c.customer_phone == phone, c.source == "online", c.status == "requested")).all()
        if any((row[0] or {}) == details and row[1] == notes for row in same):
            return result
        if len(same) >= MAX_WAITING_PER_PHONE:
            raise ValueError("Vous avez déjà plusieurs demandes en attente. La boutique doit d’abord y répondre.")
        _refuse_flood(db, desk.quotes, shop_id)
        number = (db.execute(select(func.max(c.number)).where(c.merchant_id == store.merchant_id)).scalar() or 0) + 1
        try:
            with db.begin_nested():
                row_id = db.execute(insert(desk.quotes).values(
                    merchant_id=store.merchant_id, shop_id=shop_id, number=number, trade=info.trade,
                    customer_name=name, customer_phone=phone, details=details, items=[], total_amount=0,
                    deposit_amount=0, currency_code=store.currency or "XOF", status="requested", notes=notes,
                    source="online", public_token=secrets.token_urlsafe(24), created_at=datetime.utcnow(),
                ).returning(c.id)).scalar_one()
            break
        except IntegrityError:  # numéro pris au même moment par la caisse
            if attempt == 2:
                raise
    _tell_merchant(db, store, aggregate="quote", row_id=row_id, title="Demande de devis",
                   message=f"{name} demande un devis pour « {product.name} »{_model_words(model)}. "
                           "À préparer dans Whatzabi Shop : Plus, puis Devis.")
    db.commit()
    return result
