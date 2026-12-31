"""Session-bound BFF: minimal projections, explicit tenant filters and RLS."""
import os
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, and_, cast, exists, or_

from app.merchant.identity import MerchantContext, expected_origin, is_secure, merchant_context
from app.merchant.session_service import COOKIE_NAME, extend_session
from app.merchant.verticals import SHOWCASE, configuration
from app.domains.online.internal.order_service import get_order, list_orders, order_summary, revalidate_order_reservations, update_order_status
from app.domains.core.public.service_desk import merchant_trade
from app.domains.online.foundation.theme import store_theme
from app.domains.online.internal.customer_service import get_customer, list_customers
from app.domains.online.internal.payment_service import update_payment_status
from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.internal.catalog_service import publish_product, unpublish_product
from app.domains.online.internal import gallery, media_service, media_storage, photo_cutout
from app.domains.online.internal.store_settings import store_profile_view, update_store_profile
from app.domains.online.internal.stock_settings import (
    _UNSET, read_stock_settings, update_product_stock_settings,
)
from app.domains.online.internal.stock_policy import low_stock_threshold, stock_left_by_product
from app.domains.online.internal.whatsapp_alert import alert_settings, alerts_enabled, update_alert_settings
from app.models.product import Product
from app.shared.tenancy.rls import apply_rls_context
from app.shared.notifications.model import OnlineNotification
from app.shared.notifications.web_push import web_push_enabled, web_push_public_key
from app.shared.notifications.worker import whatsapp_handoff_url
from app.shared.notifications.subscription_service import (
    SubscriptionError, parse_subscription_payload, save_subscription,
)

router = APIRouter(prefix="/merchant-api", tags=["merchant"])
STATUS = {"pending": "À confirmer", "confirmed": "Confirmée", "preparing": "En préparation",
          "ready": "Prête", "completed": "Terminée", "cancelled": "Annulée"}
PAYMENT = {"paid": "Payée", "unpaid": "À payer", "cash_on_delivery": "À encaisser à la remise",
           "mobile_money_pending": "Paiement en attente", "failed": "Paiement échoué", "refunded": "Remboursée"}


NEXT_ACTIONS = {
    "pending": [("confirmed", "Confirmer la commande"), ("cancelled", "Refuser la commande")],
    "confirmed": [("preparing", "Commencer la préparation"), ("cancelled", "Annuler la commande")],
    "preparing": [("ready", "Marquer comme prête"), ("cancelled", "Annuler la commande")],
    "ready": [("completed", "Remettre au client (terminée)"), ("cancelled", "Annuler la commande")],
}
PAYABLE = {"unpaid", "cash_on_delivery", "mobile_money_pending"}
OPEN_STATUSES = ("pending", "confirmed", "preparing", "ready")
# Écran Commandes : une file par étape. « payment » reprend la règle de payment_action_due.
ORDER_FILTERS = {
    "todo": OnlineOrder.status.in_(OPEN_STATUSES),
    **{status: OnlineOrder.status == status for status in OPEN_STATUSES},
    "payment": and_(OnlineOrder.status != "cancelled", or_(
        OnlineOrder.payment_status.in_(["unpaid", "mobile_money_pending", "failed"]),
        and_(OnlineOrder.payment_status == "cash_on_delivery", OnlineOrder.status.in_(["ready", "completed"])))),
    "done": OnlineOrder.status.in_(["completed", "cancelled"]),
}


def payment_action_due(status: str, payment_status: str) -> bool:
    """Un paiement est « à traiter » : jamais pour une commande annulée, et pour le paiement à la remise
    seulement une fois la commande prête ou remise (l'argent n'existe pas avant)."""
    if status == "cancelled":
        return False
    if payment_status == "cash_on_delivery":
        return status in {"ready", "completed"}
    return payment_status in {"unpaid", "mobile_money_pending", "failed"}


class OrderStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str


def require_module(ctx, key):
    if not any(n["key"] == key and n["enabled"] for n in configuration(ctx.store)["navigation"]):
        raise HTTPException(403, "Module non activé.")


def notifications_query(ctx):
    return ctx.db.query(OnlineNotification).filter(
        OnlineNotification.merchant_id == ctx.identity.merchant_id,
        OnlineNotification.recipient_role == "merchant", OnlineNotification.channel == "in_app")


def unread_count(ctx):
    if "notifications" not in configuration(ctx.store)["capabilities"]:
        return 0
    return notifications_query(ctx).filter(OnlineNotification.status == "unread", ~order_handled()).count()


def order_handled():
    """Vrai si la notification parle d'une commande déjà traitée : elle n'est plus « nouvelle »."""
    return exists().where(
        OnlineNotification.aggregate_type == "online_order",
        OnlineOrder.merchant_id == OnlineNotification.merchant_id,
        cast(OnlineOrder.id, String) == OnlineNotification.aggregate_id,
        OnlineOrder.status != "pending").correlate(OnlineNotification)


def notification_body(body):
    """Les anciennes notifications ont été enregistrées avec le code technique du paiement."""
    return re.sub(r"Paiement : ([a-z_]+)\.", lambda m: f"{PAYMENT[m[1]]}." if m[1] in PAYMENT else m[0], body)


def next_action(row):
    """L'étape suivante, faisable d'un geste depuis la liste (jamais un refus, jamais un stock à revalider)."""
    steps = NEXT_ACTIONS.get(row["status"])
    if not steps or (row["status"] == "pending" and (row.get("actions") or {}).get("needs_revalidation")):
        return None
    return {"status": steps[0][0], "label": steps[0][1]}


def order_projection(row):
    return {"id": row["id"], "reference": row["reference"], "status": row["status"], "next_action": next_action(row),
            "delivery_label": "Livraison" if row["delivery_mode"] == "delivery" else "Retrait", "status_label": STATUS.get(row["status"], "À vérifier"),
            "payment_label": PAYMENT.get(row["payment_status"], "À vérifier"),
            "customer_name": row["customer_name"],
            "total": row["total"], "currency": row["currency"], "created_at": row["created_at"],
            "items": [{"name": i["name"], "quantity": i["quantity"], "line_total": i["line_total"]} for i in row["items"]],
            "href": f'/merchant/orders?order_id={row["id"]}'}


def public_base_url(request) -> str:
    """L'adresse à donner aux clients : l'officielle, même si l'application est ouverte depuis une ancienne."""
    return (os.getenv("ONLINE_PUBLIC_BASE_URL") or "").strip().rstrip("/") or expected_origin(request)


@router.get("/bootstrap")
def bootstrap(request: Request, response: Response, ctx: MerchantContext = Depends(merchant_context)):
    secret = request.cookies.get(COOKIE_NAME)
    remaining = extend_session(secret=secret, db=ctx.db)
    if remaining is not None:
        response.set_cookie(COOKIE_NAME, secret, max_age=int(remaining.total_seconds()), httponly=True,
                            secure=is_secure(request), samesite="lax", path="/")
        # Le commit de la prolongation a clos la transaction : on rétablit l'isolation du commerçant.
        apply_rls_context(ctx.db, merchant_id=ctx.identity.merchant_id)
    config = configuration(ctx.store, merchant_trade(merchant_id=ctx.identity.merchant_id, db=ctx.db))
    name = ctx.store.display_name
    logo = ctx.store.logo_url or ""
    return {"merchant": {"display_name": name, "logo_url": logo if logo.startswith("/shop/media/") else None,
                         "theme": store_theme(ctx.store.primary_color), "is_public": bool(ctx.store.is_active),
                         "public_url": f"{public_base_url(request)}/shop/{ctx.store.slug}",
                         "monogram": "".join(word[0] for word in name.split()[:2]).upper() or "W",
                         "business_type": ctx.store.business_type, "business_label": config["business_label"],
                         "currency": ctx.store.currency, "country_code": ctx.store.country_code},
            "capabilities": config["capabilities"], "navigation": config["navigation"],
            "configuration_required": config["configuration_required"],
            "pending_orders": ctx.db.query(OnlineOrder).filter(
                OnlineOrder.merchant_id == ctx.identity.merchant_id, OnlineOrder.status == "pending").count(),
            "notifications": {"unread_count": unread_count(ctx), "whatsapp_available": alerts_enabled()},
            # A browser subscription can only be established on this device by PushManager.
            "pwa": {"push_enabled": web_push_enabled() and "notifications" in config["capabilities"],
                    "push_subscribed": None}}


def published_products(ctx):
    return [p for p in read_stock_settings(merchant_id=ctx.identity.merchant_id, db=ctx.db)["products"] if p["is_published"]]


def sold_out_count(ctx) -> int:
    left = stock_left_by_product(merchant_id=ctx.identity.merchant_id, db=ctx.db)
    return sum(1 for p in published_products(ctx) if p["stock_mode"] != "unlimited" and not left.get(p["product_id"]))


def setup_steps(ctx) -> list[dict]:
    """Ce qui manque encore pour une boutique présentable ; liste vide quand tout est fait."""
    if not any(n["key"] == "catalog" and n["enabled"] for n in configuration(ctx.store)["navigation"]):
        return []
    online = {p["product_id"] for p in published_products(ctx)}
    images = media_service.product_images(merchant_id=ctx.identity.merchant_id, db=ctx.db)
    steps = [("Mettre des produits en ligne", bool(online), "/merchant/catalog"),
             ("Indiquer votre numéro WhatsApp", bool(ctx.store.contact_whatsapp), "/merchant/module/profile"),
             ("Indiquer votre adresse", bool(ctx.store.address or ctx.store.city), "/merchant/module/profile")]
    if media_storage.get_storage() is not None:
        steps.insert(1, ("Ajouter des photos à vos produits", bool(online & set(images)), "/merchant/catalog?filtre=sans-photo"))
        trade = merchant_trade(merchant_id=ctx.identity.merchant_id, db=ctx.db)
        if trade:
            steps.insert(2, (f"Montrer vos {SHOWCASE[trade][0].lower()} en photo ou en vidéo",
                             gallery.count_items(merchant_id=ctx.identity.merchant_id, db=ctx.db) > 0, "/merchant/module/gallery"))
    if all(done for _, done, _ in steps):
        return []
    return [{"label": label, "done": done, "href": href} for label, done, href in steps]


@router.get("/dashboard")
def dashboard(ctx: MerchantContext = Depends(merchant_context)):
    result = {"unread_count": unread_count(ctx), "stats": [], "recent_orders": [], "urgent": [], "setup": setup_steps(ctx)}
    if not any(n["key"] == "orders" and n["enabled"] for n in configuration(ctx.store)["navigation"]):
        return result
    summary = order_summary(merchant_id=ctx.identity.merchant_id, db=ctx.db)
    labels = (("pending", "À confirmer"), ("confirmed", "À préparer"), ("preparing", "En préparation"), ("ready", "Prêtes"))
    result["stats"] = [{"label": label, "value": summary["by_status"].get(key, 0), "status": key} for key, label in labels]
    unpaid = sum(1 for status, pay in ctx.db.query(OnlineOrder.status, OnlineOrder.payment_status).filter(
        OnlineOrder.merchant_id == ctx.identity.merchant_id, OnlineOrder.status != "cancelled",
        OnlineOrder.payment_status.in_(["unpaid", "cash_on_delivery", "mobile_money_pending", "failed"])).all()
        if payment_action_due(status, pay))
    result["stats"].append({"label": "Paiements à traiter", "value": unpaid, "status": "payment"})
    for label, value, href in (
            ("Stocks à revalider", summary["attention"]["needs_revalidation"], "/merchant/orders?status=pending"),
            ("Paiements à traiter", unpaid, "/merchant/orders?status=payment"),
            ("Produits en ligne épuisés", sold_out_count(ctx), "/merchant/module/stock")):
        if value:
            result["urgent"].append({"label": label, "value": value, "href": href})
    rows = list_orders(merchant_id=ctx.identity.merchant_id, db=ctx.db, limit=5)
    result["recent_orders"] = [order_projection(r) for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)]
    return result


@router.get("/orders")
def orders(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
           order_id: int | None = Query(None, ge=1), status: str | None = Query(None, max_length=20), ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "orders")
    if order_id is not None:
        row = get_order(merchant_id=ctx.identity.merchant_id, order_id=order_id, db=ctx.db)
        if row is None:
            raise HTTPException(404, "Commande introuvable.")
        detail = order_projection(row)
        needs_revalidation = bool((row.get("actions") or {}).get("needs_revalidation"))
        detail["needs_revalidation"] = needs_revalidation
        detail["actions"] = [{"status": s, "label": l} for s, l in NEXT_ACTIONS.get(row["status"], [])
                             if not (needs_revalidation and s == "confirmed")]
        detail["payment_actions"] = ([{"status": "paid", "label": "Marquer comme payée"}]
                                      if row["payment_status"] in PAYABLE and payment_action_due(row["status"], row["payment_status"]) else [])
        # Téléphone, adresse et note : seulement sur la fiche d'une commande, jamais dans les listes.
        detail["customer"] = {"name": row["customer_name"], "phone": row["customer_phone"]}
        detail["delivery"] = {"label": "Livraison" if row["delivery_mode"] == "delivery" else "Retrait en boutique",
                              "address": row["delivery_address"] if row["delivery_mode"] == "delivery" else None}
        detail["notes"] = row["notes"]
        try:
            detail["whatsapp_url"] = whatsapp_handoff_url(
                recipient=row["customer_phone"], message=f'Bonjour, à propos de votre commande {row["reference"]}.')
        except ValueError:
            detail["whatsapp_url"] = None
        return {"items": [detail], "has_more": False}
    if status is not None and status not in ORDER_FILTERS:
        raise HTTPException(400, "Paramètres non autorisés.")
    conditions = (ORDER_FILTERS[status],) if status else ()
    mine = ctx.db.query(OnlineOrder).filter(OnlineOrder.merchant_id == ctx.identity.merchant_id)
    rows = list_orders(merchant_id=ctx.identity.merchant_id, db=ctx.db, limit=limit, offset=offset, conditions=conditions)
    return {"items": [order_projection(row) for row in rows], "has_more": offset + len(rows) < mine.filter(*conditions).count(),
            "counts": {key: mine.filter(rule).count() for key, rule in ORDER_FILTERS.items()}}


def customer_projection(row, store):
    try:
        chat = whatsapp_handoff_url(recipient=row["phone"], message=f"Bonjour {row['name']}, ici {store.display_name}.")
    except ValueError:
        chat = None
    return {**row, "currency": store.currency, "whatsapp_url": chat, "href": f'/merchant/module/customers?client={row["id"]}'}


@router.get("/customers")
def customers(client: int | None = Query(None, ge=1), ctx: MerchantContext = Depends(merchant_context)):
    """Les clients de la boutique, ou la fiche de l'un d'eux (désigné par l'une de ses commandes)."""
    require_module(ctx, "customers")
    merchant_id = ctx.identity.merchant_id
    if client is None:
        return {"items": [customer_projection(row, ctx.store) for row in list_customers(merchant_id=merchant_id, db=ctx.db)]}
    row = get_customer(merchant_id=merchant_id, order_id=client, db=ctx.db)
    if row is None:
        raise HTTPException(404, "Client introuvable.")
    history = list_orders(merchant_id=merchant_id, db=ctx.db, limit=50, conditions=(OnlineOrder.customer_phone == row["phone"],))
    return {"customer": customer_projection(row, ctx.store),
            "orders": [order_projection(r) for r in sorted(history, key=lambda r: r["created_at"], reverse=True)]}


class StoreProfilePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = None
    description: str | None = None
    primary_color: str | None = None
    contact_whatsapp: str | None = None
    address: str | None = None
    city: str | None = None


def _store_view(store):
    return {**store_profile_view(store), "theme": store_theme(store.primary_color), "logo_url": store.logo_url, "banner_url": store.banner_url,
            "media_enabled": media_storage.get_storage() is not None}


@router.get("/store")
def store_profile(ctx: MerchantContext = Depends(merchant_context)):
    return _store_view(ctx.store)


class MediaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    product_id: int | None = None
    data: str | None = None


@router.post("/media")
def upload_media(payload: MediaPayload, ctx: MerchantContext = Depends(merchant_context)):
    """Enregistre le logo, la bannière ou la photo d'un produit (image déjà compressée par l'appli)."""
    try:
        res = media_service.save_image(store=ctx.store, kind=payload.kind, data=payload.data, product_id=payload.product_id, db=ctx.db)
    except ValueError as exc:  # inclut MediaUnavailable
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None
    return res


@router.post("/media/remove")
def remove_media(payload: MediaPayload, ctx: MerchantContext = Depends(merchant_context)):
    try:
        media_service.remove_image(store=ctx.store, kind=payload.kind, product_id=payload.product_id, db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None
    return {"ok": True}


class GalleryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=200)
    video_url: str | None = Field(default=None, max_length=1000)
    product_id: int | None = Field(default=None, ge=1)
    photo: str | None = Field(default=None, max_length=2_100_000)
    remove_photo: bool = False


def gallery_view(ctx):
    merchant_id = ctx.identity.merchant_id
    trade = merchant_trade(merchant_id=merchant_id, db=ctx.db)
    if trade is None:
        raise HTTPException(403, "Module non activé.")
    require_module(ctx, "catalog")
    menu, word = SHOWCASE[trade]
    return {"items": gallery.list_items(merchant_id=merchant_id, db=ctx.db), "services": gallery.service_choices(merchant_id=merchant_id, db=ctx.db),
            "media_enabled": gallery.media_enabled(), "max": gallery.MAX_ITEMS, "word": word, "plural": menu.lower(), "trade": trade}


def _gallery_change(ctx, task):
    gallery_view(ctx)  # refuse avant toute écriture un commerce sans ce module
    try:
        task()
    except (LookupError, ValueError) as exc:  # inclut MediaUnavailable
        ctx.db.rollback()
        raise HTTPException(404 if isinstance(exc, LookupError) else 400, str(exc)) from None
    apply_rls_context(ctx.db, merchant_id=ctx.identity.merchant_id)
    return gallery_view(ctx)


@router.get("/gallery")
def read_gallery(ctx: MerchantContext = Depends(merchant_context)):
    return gallery_view(ctx)


@router.post("/gallery")
def add_gallery_item(payload: GalleryPayload, ctx: MerchantContext = Depends(merchant_context)):
    return _gallery_change(ctx, lambda: gallery.save_item(store=ctx.store, db=ctx.db, **payload.model_dump()))


@router.put("/gallery/{item_id}")
def change_gallery_item(item_id: int, payload: GalleryPayload, ctx: MerchantContext = Depends(merchant_context)):
    return _gallery_change(ctx, lambda: gallery.save_item(store=ctx.store, db=ctx.db, item_id=item_id, **payload.model_dump()))


@router.delete("/gallery/{item_id}")
def delete_gallery_item(item_id: int, ctx: MerchantContext = Depends(merchant_context)):
    return _gallery_change(ctx, lambda: gallery.delete_item(store=ctx.store, item_id=item_id, db=ctx.db))


@router.post("/gallery/{item_id}/first")
def put_gallery_item_first(item_id: int, ctx: MerchantContext = Depends(merchant_context)):
    return _gallery_change(ctx, lambda: gallery.put_first(store=ctx.store, item_id=item_id, db=ctx.db))


class CutoutPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int


class CutoutDecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep: bool


def _cutout_call(ctx, task):
    try:
        return task()
    except ValueError as exc:
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None
    except photo_cutout.CutoutUnavailable as exc:
        ctx.db.rollback()
        raise HTTPException(503, str(exc)) from None


@router.post("/photo-cutouts")
def create_photo_cutout(payload: CutoutPayload, ctx: MerchantContext = Depends(merchant_context)):
    """Essaie le fond blanc sur la photo d'un produit : renvoie l'avant/après, sans rien changer."""
    require_module(ctx, "catalog")
    return _cutout_call(ctx, lambda: photo_cutout.create_preview(
        merchant_id=ctx.identity.merchant_id, product_id=payload.product_id, db=ctx.db))


class CutoutBatchPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_ids: list[int] = Field(max_length=500)


class CutoutDecisionsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cutout_ids: list[int] = Field(min_length=1, max_length=20)
    keep: bool


@router.get("/photo-cutouts")
def open_photo_cutouts(ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "catalog")
    return photo_cutout.list_open(merchant_id=ctx.identity.merchant_id, db=ctx.db)


@router.post("/photo-cutouts/batch")
def create_photo_cutout_batch(payload: CutoutBatchPayload, ctx: MerchantContext = Depends(merchant_context)):
    """Lance plusieurs photos : le traitement continue même si le commerçant quitte l'écran."""
    require_module(ctx, "catalog")
    return {"queued": _cutout_call(ctx, lambda: photo_cutout.enqueue(
        merchant_id=ctx.identity.merchant_id, product_ids=payload.product_ids, db=ctx.db))}


@router.post("/photo-cutouts/decisions")
def decide_photo_cutouts(payload: CutoutDecisionsPayload, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "catalog")
    return photo_cutout.decide_many(merchant_id=ctx.identity.merchant_id, cutout_ids=payload.cutout_ids, keep=payload.keep, db=ctx.db)


@router.post("/photo-cutouts/{cutout_id}")
def decide_photo_cutout(cutout_id: int, payload: CutoutDecisionPayload, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "catalog")
    return _cutout_call(ctx, lambda: photo_cutout.decide(
        merchant_id=ctx.identity.merchant_id, cutout_id=cutout_id, keep=payload.keep, db=ctx.db))


@router.put("/store")
def update_store(payload: StoreProfilePayload, ctx: MerchantContext = Depends(merchant_context)):
    """Le commerçant règle l'apparence et le contact de sa vitrine (liste fermée de champs)."""
    try:
        update_store_profile(store=ctx.store, fields=payload.model_dump(include=payload.model_fields_set), db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None
    return _store_view(ctx.store)


@router.get("/notifications")
def notifications(ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "notifications")
    rows = notifications_query(ctx).add_columns(order_handled()).order_by(OnlineNotification.created_at.desc(), OnlineNotification.id.desc()).limit(100).all()
    return {"unread_count": unread_count(ctx), "items": [
        {"id": row.id, "title": row.title, "body": notification_body(row.body), "read": row.status == "read" or handled, "created_at": row.created_at,
         "href": f"/merchant/orders?order_id={int(row.aggregate_id)}" if row.aggregate_type == "online_order" and row.aggregate_id.isdigit()
         and any(n["key"] == "orders" and n["enabled"] for n in configuration(ctx.store)["navigation"]) else None}
        for row, handled in rows]}


@router.patch("/notifications/{notification_id}/read")
def mark_read(notification_id: int, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "notifications")
    row = notifications_query(ctx).filter(OnlineNotification.id == notification_id).first()
    if row is None:
        raise HTTPException(404, "Notification introuvable.")
    row.status = "read"
    row.read_at = row.read_at or datetime.utcnow()
    result = {"id": row.id, "read": True}
    ctx.db.commit()
    return result


@router.get("/push/config")
def push_config(ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "notifications")
    enabled = web_push_enabled()
    return {"enabled": enabled, "public_key": web_push_public_key() if enabled else None}


@router.post("/push-subscriptions", status_code=201)
async def subscribe(request: Request, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "notifications")
    if not web_push_enabled():
        raise HTTPException(503, "Les notifications Push ne sont pas disponibles.")
    try:
        payload = parse_subscription_payload(await request.json())
        save_subscription(merchant_id=ctx.identity.merchant_id, payload=payload, db=ctx.db)
    except ValueError:
        raise HTTPException(422, "Souscription Web Push invalide.") from None
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return {"active": True}


class WhatsappAlertPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool
    phone: str | None = None


@router.get("/whatsapp-alert")
def whatsapp_alert(ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "notifications")
    return alert_settings(ctx.store)


@router.put("/whatsapp-alert")
def change_whatsapp_alert(payload: WhatsappAlertPayload, ctx: MerchantContext = Depends(merchant_context)):
    """Le commerçant demande ou arrête lui-même les messages WhatsApp ; arrêter reste toujours possible."""
    require_module(ctx, "notifications")
    if payload.active and not alerts_enabled():
        raise HTTPException(409, "Les messages WhatsApp ne sont pas encore disponibles.")
    try:
        return update_alert_settings(store=ctx.store, active=payload.active, phone=payload.phone, db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None


STOCK_MODE_LABELS = {"tracked": "Je suis mon stock", "daily": "Quantité du jour", "unlimited": "Sur commande"}


class CatalogPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    published: bool | None = None
    stock_mode: str | None = None
    daily_quantity: int | None = None


def catalog_view(ctx):
    merchant_id = ctx.identity.merchant_id
    settings = read_stock_settings(merchant_id=merchant_id, db=ctx.db)["products"]
    prices = dict(ctx.db.query(Product.id, Product.price).filter(Product.merchant_id == merchant_id).all())
    left = stock_left_by_product(merchant_id=merchant_id, db=ctx.db)
    images = media_service.product_images(merchant_id=merchant_id, db=ctx.db)
    cutout, white = photo_cutout.catalog_state(merchant_id=merchant_id, db=ctx.db)
    items = [{"product_id": p["product_id"], "name": p["name"], "price": prices.get(p["product_id"], 0),
              "image_url": images.get(p["product_id"]), "white_background": images.get(p["product_id"]) in white,
              "currency": ctx.store.currency, "is_published": p["is_published"], "stock_mode": p["stock_mode"],
              "stock_mode_label": STOCK_MODE_LABELS[p["stock_mode"]], "daily_quantity": p["daily_quantity"],
              "stock_left": left.get(p["product_id"]), "service_minutes": p["service_minutes"]}
             for p in settings]
    return {"items": items, "total_count": len(items), "media_enabled": media_storage.get_storage() is not None,
            "cutout": cutout, "low_stock_threshold": low_stock_threshold(merchant_id=merchant_id, db=ctx.db),
            "published_count": sum(1 for i in items if i["is_published"])}


@router.get("/catalog")
def catalog(ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "catalog")
    return catalog_view(ctx)


@router.put("/catalog/{product_id}")
def update_catalog_product(product_id: int, payload: CatalogPayload, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "catalog")
    merchant_id = ctx.identity.merchant_id
    given = payload.model_fields_set
    try:
        if payload.published is True:
            publish_product(merchant_id=merchant_id, product_id=product_id, db=ctx.db)
        elif payload.published is False:
            unpublish_product(merchant_id=merchant_id, product_id=product_id, db=ctx.db)
        if given & {"stock_mode", "daily_quantity"}:
            update_product_stock_settings(
                merchant_id=merchant_id, product_id=product_id, db=ctx.db,
                stock_mode=payload.stock_mode if "stock_mode" in given else _UNSET,
                daily_quantity=payload.daily_quantity if "daily_quantity" in given else _UNSET,
            )
    except ValueError as exc:
        ctx.db.rollback()
        raise HTTPException(400, str(exc)) from None
    view = catalog_view(ctx)
    item = next((i for i in view["items"] if i["product_id"] == product_id), None)
    if item is None:
        raise HTTPException(404, "Produit introuvable.")
    return {"item": item, "published_count": view["published_count"], "total_count": view["total_count"]}


@router.post("/catalog/publish-all")
def publish_all(ctx: MerchantContext = Depends(merchant_context)):
    """Publie d'un geste les produits complets (nom et prix) pas encore en ligne."""
    require_module(ctx, "catalog")
    merchant_id = ctx.identity.merchant_id
    products = read_stock_settings(merchant_id=merchant_id, db=ctx.db)["products"]
    published = {p["product_id"] for p in products if p["is_published"]}
    offered = {p["product_id"] for p in products}
    todo = [pid for pid, name, price in ctx.db.query(Product.id, Product.name, Product.price).filter(Product.merchant_id == merchant_id).all()
            if pid in offered - published and (name or "").strip() and (price or 0) > 0]
    for product_id in todo:
        publish_product(merchant_id=merchant_id, product_id=product_id, db=ctx.db)
    return {**catalog_view(ctx), "newly_published": len(todo)}


def _order_error(exc: ValueError) -> HTTPException:
    message = str(exc)
    return HTTPException(404 if "introuvable" in message.lower() else 409, message)


@router.patch("/orders/{order_id}/status")
def change_order_status(order_id: int, payload: OrderStatusBody, ctx: MerchantContext = Depends(merchant_context)):
    """Le commerçant fait avancer sa commande ; la sortie de stock se fait à « terminée »."""
    require_module(ctx, "orders")
    try:
        update_order_status(merchant_id=ctx.identity.merchant_id, order_id=order_id, status=payload.status, db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise _order_error(exc) from None
    return order_projection(get_order(merchant_id=ctx.identity.merchant_id, order_id=order_id, db=ctx.db))


@router.post("/orders/{order_id}/revalidate")
def revalidate_order(order_id: int, ctx: MerchantContext = Depends(merchant_context)):
    """Re-réserve le stock d'une commande dont la réservation a expiré."""
    require_module(ctx, "orders")
    try:
        revalidate_order_reservations(merchant_id=ctx.identity.merchant_id, order_id=order_id, db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise _order_error(exc) from None
    return order_projection(get_order(merchant_id=ctx.identity.merchant_id, order_id=order_id, db=ctx.db))


@router.patch("/orders/{order_id}/payment")
def change_order_payment(order_id: int, payload: OrderStatusBody, ctx: MerchantContext = Depends(merchant_context)):
    require_module(ctx, "orders")
    if payload.status not in {"paid", "failed"}:
        raise HTTPException(400, "Statut de paiement non autorisé.")
    try:
        update_payment_status(merchant_id=ctx.identity.merchant_id, order_id=order_id, status=payload.status, db=ctx.db)
    except ValueError as exc:
        ctx.db.rollback()
        raise _order_error(exc) from None
    return order_projection(get_order(merchant_id=ctx.identity.merchant_id, order_id=order_id, db=ctx.db))
