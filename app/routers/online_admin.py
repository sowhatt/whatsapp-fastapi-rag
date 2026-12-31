import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import false
from sqlalchemy.orm import Session

from app.domains.online.internal.catalog_models import OnlineProductImage, OnlineProductPublication

from app.db.session import get_db
from app.domains.online.internal.models import OnlineStore
from app.domains.online.internal.store_service import get_or_create_store, get_store_capabilities, update_store
from app.models.product import Product
from app.models.merchant import Merchant
from app.models.shop import Shop
from app.merchant.session_service import issue_login_link, revoke_all_sessions
from app.domains.core.public.stock import stock_position
from app.domains.online.internal.catalog_service import add_product_image, publish_product, unpublish_product
from app.domains.online.internal.order_service import cleanup_expired_order_reservations, get_order, list_orders, order_summary, revalidate_order_reservations, update_order_status
from app.domains.online.internal.payment_service import update_payment_status
from app.domains.online.internal import photo_cutout
from app.domains.online.internal.pilot_readiness import pilot_readiness
from app.domains.online.internal.stock_settings import (
    read_stock_settings,
    update_product_stock_settings,
    update_store_stock_settings,
)
from app.domains.online.internal.schema_audit import audit_online_schema
from app.shared.notifications.model import OnlineNotification
from app.shared.notifications.push_model import WebPushSubscription
from app.shared.notifications.subscription_service import (
    SubscriptionError,
    WebPushSubscriptionPayload,
    parse_subscription_payload,
    save_subscription,
)
from app.shared.notifications.web_push import web_push_enabled, web_push_public_key
from app.shared.tenancy.rls import apply_rls_context
from app.services.subscription_access_service import evaluate_subscription_access
from app.shared.notifications.worker import whatsapp_handoff_url


router = APIRouter(prefix="/online-admin", tags=["online-admin"])


class StoreCreatePayload(BaseModel):
    slug: str | None = Field(default=None, max_length=80)
    display_name: str | None = Field(default=None, max_length=150)
    business_type: str = Field(default="commerce", max_length=30)
    capabilities: list[str] | None = None


class StoreUpdatePayload(BaseModel):
    display_name: str | None = Field(default=None, max_length=150)
    business_type: str | None = Field(default=None, max_length=30)
    capabilities: list[str] | None = None
    description: str | None = Field(default=None, max_length=500)
    logo_url: str | None = Field(default=None, max_length=1000)
    banner_url: str | None = Field(default=None, max_length=1000)
    primary_color: str | None = Field(default=None, max_length=20)
    accent_color: str | None = Field(default=None, max_length=20)
    template: str | None = Field(default=None, max_length=30)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    seo_title: str | None = Field(default=None, max_length=180)
    seo_description: str | None = Field(default=None, max_length=320)
    canonical_domain: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=30)
    latitude: str | None = Field(default=None, max_length=40)
    longitude: str | None = Field(default=None, max_length=40)
    is_active: bool | None = None


class StockSettingsPayload(BaseModel):
    fulfilment_shop_id: int | None = None
    stock_buffer: int | None = None
    low_stock_threshold: int | None = None


class ProductStockPayload(BaseModel):
    stock_mode: str | None = Field(default=None, max_length=20)
    daily_quantity: int | None = None
    stock_buffer_override: int | None = None


class PublishProductPayload(BaseModel):
    description: str | None = Field(default=None, max_length=500)
    show_stock: bool = False
    seo_slug: str | None = Field(default=None, max_length=120)
    seo_title: str | None = Field(default=None, max_length=180)
    seo_description: str | None = Field(default=None, max_length=320)


class OrderStatusPayload(BaseModel):
    status: str = Field(min_length=3, max_length=30)


class PaymentStatusPayload(BaseModel):
    status: str = Field(min_length=3, max_length=30)


class OnlineProductImagePayload(BaseModel):
    image_url: HttpUrl
    storage_key: str | None = Field(default=None, max_length=500)
    is_primary: bool = True


async def _web_push_subscription_payload(request: Request) -> WebPushSubscriptionPayload:
    # Pydantic's standard HTTP errors echo `input`, including userinfo in an
    # invalid endpoint or a subscription auth secret. Sanitize the whole body.
    try:
        return parse_subscription_payload(await request.json())
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    except ValueError:
        raise HTTPException(status_code=422, detail="Souscription Web Push invalide.") from None


class WebPushUnsubscribePayload(BaseModel):
    endpoint: HttpUrl


def _store_payload(store: OnlineStore):
    return {
        "id": store.id,
        "merchant_id": store.merchant_id,
        "slug": store.slug,
        "display_name": store.display_name,
        "description": store.description,
        "logo_url": store.logo_url,
        "banner_url": store.banner_url,
        "primary_color": store.primary_color,
        "accent_color": store.accent_color,
        "business_type": store.business_type,
        "capabilities": list(get_store_capabilities(store)),
        "template": store.template,
        "currency": store.currency,
        "country_code": store.country_code,
        "seo_title": store.seo_title,
        "seo_description": store.seo_description,
        "canonical_domain": store.canonical_domain,
        "address": store.address,
        "city": store.city,
        "postal_code": store.postal_code,
        "latitude": store.latitude,
        "longitude": store.longitude,
        "is_active": store.is_active,
    }


@router.post("/merchants/{merchant_id}/store", status_code=201)
def create_online_store(
    merchant_id: int,
    payload: StoreCreatePayload,
    db: Session = Depends(get_db),
):
    try:
        store = get_or_create_store(
            merchant_id=merchant_id,
            db=db,
            slug=payload.slug,
            display_name=payload.display_name,
            business_type=payload.business_type,
            capabilities=payload.capabilities,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _store_payload(store)


@router.get("/merchants")
def find_merchants(q: str = Query(min_length=2, max_length=60), db: Session = Depends(get_db)):
    """Retrouve un commerçant par son nom, celui de l'une de ses boutiques ou son numéro (lecture seule)."""
    like = f"%{q.strip()}%"
    shops = db.query(Shop).filter(Shop.name.ilike(like)).all()
    digits = "".join(ch for ch in q if ch.isdigit())
    by_phone = Merchant.whatsapp_number.contains(digits) if len(digits) >= 6 else false()
    merchants = (
        db.query(Merchant)
        .filter((Merchant.shop_name.ilike(like)) | by_phone | (Merchant.id.in_({s.merchant_id for s in shops} or {-1})))
        .order_by(Merchant.id).limit(20).all()
    )
    result = []
    for m in merchants:
        store = db.query(OnlineStore).filter(OnlineStore.merchant_id == m.id).first()
        own_shops = db.query(Shop).filter(Shop.merchant_id == m.id).order_by(Shop.id).all()
        result.append({
            "merchant_id": m.id, "shop_name": m.shop_name,
            "shops": [{"shop_id": s.id, "name": s.name, "active": bool(s.is_active)} for s in own_shops],
            "has_online_store": store is not None,
            # Seulement la fin du numéro : assez pour reconnaître le commerçant, sans exposer son contact.
            "phone_hint": "•••• " + str(m.whatsapp_number)[-4:],
            "access_allowed": evaluate_subscription_access(m).allowed,
            "photo_credits": ({"left": photo_cutout.credits_left(merchant_id=m.id, db=db), **photo_cutout.offer()}
                              if store is not None and photo_cutout.enabled_for(merchant_id=m.id, db=db) else None),
            "online_store": None if store is None else {
                "display_name": store.display_name, "slug": store.slug, "is_active": bool(store.is_active)},
        })
    return result


@router.post("/merchants/{merchant_id}/login-link", status_code=201)
def create_merchant_login_link(merchant_id: int, request: Request, response: Response, db: Session = Depends(get_db)):
    """Lien de connexion à usage unique (24 h) à transmettre au commerçant, par exemple sur WhatsApp."""
    response.headers["Cache-Control"] = "no-store"
    merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first()
    if merchant is None:
        raise HTTPException(404, "Commerçant introuvable.")
    if db.query(OnlineStore).filter(OnlineStore.merchant_id == merchant_id).first() is None:
        raise HTTPException(409, "Créez d'abord la boutique Online de ce commerçant.")
    secret, expires = issue_login_link(merchant_id=merchant_id, db=db)
    base = (os.getenv("ONLINE_PUBLIC_BASE_URL") or str(request.base_url)).strip().rstrip("/")
    url = f"{base}/merchant/connexion?t={secret}"
    try:
        whatsapp_url = whatsapp_handoff_url(recipient=merchant.whatsapp_number, message=(
            f"Bonjour, voici votre lien pour ouvrir votre boutique Whatzabi : {url}\n"
            "Il fonctionne une seule fois, pendant 24 heures. Ne le transmettez à personne."))
    except ValueError:
        whatsapp_url = None
    return {"url": url, "expires_at": expires.isoformat() + "Z", "whatsapp_url": whatsapp_url}


class PhotoCreditsPayload(BaseModel):
    quantity: int = Field(ge=-1000, le=1000)
    amount_fcfa: int = Field(ge=-1_000_000, le=1_000_000)


@router.post("/merchants/{merchant_id}/photo-credits", status_code=201)
def add_photo_credits(merchant_id: int, payload: PhotoCreditsPayload, db: Session = Depends(get_db)):
    """Crédits « fond blanc » payés par le commerçant, ou correction d'une erreur (quantité négative)."""
    if payload.quantity == 0:
        raise HTTPException(400, "Indiquez un nombre de photos.")
    if db.query(OnlineStore).filter(OnlineStore.merchant_id == merchant_id).first() is None:
        raise HTTPException(404, "Boutique Online introuvable")
    try:
        left = photo_cutout.add_credits(merchant_id=merchant_id, quantity=payload.quantity, amount_fcfa=payload.amount_fcfa, db=db)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from None
    return {"left": left, **photo_cutout.offer()}


@router.post("/merchants/{merchant_id}/sessions/revoke")
def revoke_merchant_sessions(merchant_id: int, db: Session = Depends(get_db)):
    return {"revoked": revoke_all_sessions(merchant_id=merchant_id, db=db)}


@router.get("/merchants/{merchant_id}/store")
def read_online_store(merchant_id: int, db: Session = Depends(get_db)):
    store = db.query(OnlineStore).filter(OnlineStore.merchant_id == merchant_id).first()
    if store is None:
        raise HTTPException(status_code=404, detail="Boutique Online introuvable")
    return _store_payload(store)


@router.patch("/merchants/{merchant_id}/store")
def patch_online_store(
    merchant_id: int,
    payload: StoreUpdatePayload,
    db: Session = Depends(get_db),
):
    try:
        store = update_store(
            merchant_id=merchant_id,
            db=db,
            **payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _store_payload(store)


@router.get("/merchants/{merchant_id}/stock-settings")
def read_online_stock_settings(merchant_id: int, db: Session = Depends(get_db)):
    apply_rls_context(db, merchant_id=merchant_id)
    return read_stock_settings(merchant_id=merchant_id, db=db)


@router.patch("/merchants/{merchant_id}/stock-settings")
def patch_online_stock_settings(
    merchant_id: int, payload: StockSettingsPayload, db: Session = Depends(get_db),
):
    try:
        return update_store_stock_settings(
            merchant_id=merchant_id, db=db, **payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/merchants/{merchant_id}/products/{product_id}/stock-settings")
def patch_online_product_stock_settings(
    merchant_id: int, product_id: int, payload: ProductStockPayload, db: Session = Depends(get_db),
):
    try:
        return update_product_stock_settings(
            merchant_id=merchant_id, product_id=product_id, db=db,
            **payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/merchants/{merchant_id}/catalog")
def read_online_catalog_admin(merchant_id: int, db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .filter(Product.merchant_id == merchant_id)
        .order_by(Product.name)
        .all()
    )

    result = []
    for product in products:
        publication = (
            db.query(OnlineProductPublication)
            .filter(
                OnlineProductPublication.merchant_id == merchant_id,
                OnlineProductPublication.product_id == product.id,
            )
            .first()
        )
        image = (
            db.query(OnlineProductImage)
            .filter(
                OnlineProductImage.merchant_id == merchant_id,
                OnlineProductImage.product_id == product.id,
            )
            .order_by(OnlineProductImage.is_primary.desc(), OnlineProductImage.position, OnlineProductImage.id)
            .first()
        )
        stock = stock_position(product=product, db=db)
        result.append(
            {
                "product_id": product.id,
                "name": product.name,
                "price": product.price,
                **stock,
                "is_published": bool(publication and publication.is_published),
                "show_stock": bool(publication and publication.show_stock),
                "seo_slug": publication.seo_slug if publication else None,
                "seo_title": publication.seo_title if publication else None,
                "description": publication.description if publication else None,
                "image_url": image.image_url if image else None,
            }
        )
    return result


@router.put("/merchants/{merchant_id}/products/{product_id}/publication")
def publish_online_product(
    merchant_id: int,
    product_id: int,
    payload: PublishProductPayload,
    db: Session = Depends(get_db),
):
    try:
        publication = publish_product(
            merchant_id=merchant_id,
            product_id=product_id,
            db=db,
            **payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "product_id": product_id,
        "is_published": publication.is_published,
        "seo_slug": publication.seo_slug,
        "seo_title": publication.seo_title,
        "seo_description": publication.seo_description,
    }


@router.delete("/merchants/{merchant_id}/products/{product_id}/publication")
def unpublish_online_product(
    merchant_id: int,
    product_id: int,
    db: Session = Depends(get_db),
):
    unpublish_product(
        merchant_id=merchant_id,
        product_id=product_id,
        db=db,
    )
    return {"product_id": product_id, "is_published": False}


@router.post("/merchants/{merchant_id}/products/{product_id}/images", status_code=201)
def create_online_product_image(
    merchant_id: int,
    product_id: int,
    payload: OnlineProductImagePayload,
    db: Session = Depends(get_db),
):
    try:
        image = add_product_image(
            merchant_id=merchant_id,
            product_id=product_id,
            image_url=str(payload.image_url),
            storage_key=payload.storage_key,
            is_primary=payload.is_primary,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "id": image.id,
        "product_id": image.product_id,
        "image_url": image.image_url,
        "is_primary": image.is_primary,
    }



@router.get("/merchants/{merchant_id}/orders")
def read_online_orders(
    merchant_id: int,
    status: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    return list_orders(
        merchant_id=merchant_id,
        status=status,
        query=q,
        limit=max(1, min(limit, 100)),
        offset=max(0, offset),
        db=db,
    )


@router.get("/merchants/{merchant_id}/orders/{order_id}")
def read_online_order(
    merchant_id: int,
    order_id: int,
    db: Session = Depends(get_db),
):
    order = get_order(merchant_id=merchant_id, order_id=order_id, db=db)
    if order is None:
        raise HTTPException(status_code=404, detail="Commande Online introuvable")
    return order


@router.patch("/merchants/{merchant_id}/orders/{order_id}/status")
def patch_online_order_status(
    merchant_id: int,
    order_id: int,
    payload: OrderStatusPayload,
    db: Session = Depends(get_db),
):
    try:
        return update_order_status(
            merchant_id=merchant_id,
            order_id=order_id,
            status=payload.status,
            db=db,
        )
    except ValueError as exc:
        message = str(exc)
        status_code = 404 if "introuvable" in message.lower() else 409
        raise HTTPException(status_code=status_code, detail=message) from exc



@router.post("/merchants/{merchant_id}/orders/reservations/cleanup")
def cleanup_online_order_reservations(
    merchant_id: int,
    db: Session = Depends(get_db),
):
    expired = cleanup_expired_order_reservations(
        merchant_id=merchant_id,
        db=db,
    )
    return {"expired_reservations": expired}



@router.post("/merchants/{merchant_id}/orders/{order_id}/reservations/revalidate")
def revalidate_online_order_reservations(
    merchant_id: int,
    order_id: int,
    db: Session = Depends(get_db),
):
    try:
        return revalidate_order_reservations(
            merchant_id=merchant_id,
            order_id=order_id,
            db=db,
        )
    except ValueError as exc:
        db.rollback()
        message = str(exc)
        status_code = 404 if "introuvable" in message.lower() else 409
        raise HTTPException(status_code=status_code, detail=message) from exc



@router.get("/merchants/{merchant_id}/orders-summary")
def read_online_orders_summary(
    merchant_id: int,
    db: Session = Depends(get_db),
):
    return order_summary(
        merchant_id=merchant_id,
        db=db,
    )



@router.patch("/merchants/{merchant_id}/orders/{order_id}/payment-status")
def patch_online_order_payment_status(
    merchant_id: int,
    order_id: int,
    payload: PaymentStatusPayload,
    db: Session = Depends(get_db),
):
    try:
        update_payment_status(
            merchant_id=merchant_id,
            order_id=order_id,
            status=payload.status,
            db=db,
        )
        order = get_order(
            merchant_id=merchant_id,
            order_id=order_id,
            db=db,
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Commande Online introuvable")
        return order
    except ValueError as exc:
        db.rollback()
        message = str(exc)
        status_code = 404 if "introuvable" in message.lower() else 409
        raise HTTPException(status_code=status_code, detail=message) from exc



@router.get("/merchants/{merchant_id}/pilot-readiness")
def read_online_pilot_readiness(
    merchant_id: int,
    stale_minutes: int = 30,
    db: Session = Depends(get_db),
):
    return pilot_readiness(
        merchant_id=merchant_id,
        db=db,
        stale_minutes=max(5, min(stale_minutes, 1440)),
    )



@router.get("/schema-audit")
def read_online_schema_audit(
    db: Session = Depends(get_db),
):
    return audit_online_schema(db=db)



@router.get("/merchants/{merchant_id}/notifications")
def read_online_notifications(
    merchant_id: int,
    status: str | None = None,
    recipient_role: str | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    apply_rls_context(db, merchant_id=merchant_id)
    query = db.query(OnlineNotification).filter(
        OnlineNotification.merchant_id == merchant_id
    )
    if status:
        query = query.filter(OnlineNotification.status == status)
    if recipient_role:
        query = query.filter(OnlineNotification.recipient_role == recipient_role)
    rows = (
        query.order_by(OnlineNotification.created_at.desc(), OnlineNotification.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return [
        {
            "id": row.id,
            "merchant_id": row.merchant_id,
            "aggregate_type": row.aggregate_type,
            "aggregate_id": row.aggregate_id,
            "recipient_role": row.recipient_role,
            "channel": row.channel,
            "title": row.title,
            "body": row.body,
            "action_url": row.action_url,
            "status": row.status,
            "created_at": row.created_at,
            "read_at": row.read_at,
        }
        for row in rows
    ]


@router.patch("/merchants/{merchant_id}/notifications/{notification_id}/read")
def mark_online_notification_read(
    merchant_id: int,
    notification_id: int,
    db: Session = Depends(get_db),
):
    from datetime import datetime

    apply_rls_context(db, merchant_id=merchant_id)
    row = (
        db.query(OnlineNotification)
        .filter(
            OnlineNotification.id == notification_id,
            OnlineNotification.merchant_id == merchant_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Notification introuvable")
    if row.status != "read":
        row.status = "read"
        row.read_at = datetime.utcnow()
        db.commit()
        apply_rls_context(db, merchant_id=merchant_id)
        db.refresh(row)
    return {
        "id": row.id,
        "status": row.status,
        "read_at": row.read_at,
    }



@router.get("/push/config")
def read_web_push_config():
    enabled = web_push_enabled()
    return {
        "enabled": enabled,
        "public_key": web_push_public_key() if enabled else None,
    }


@router.post("/merchants/{merchant_id}/push-subscriptions", status_code=201)
def create_web_push_subscription(
    merchant_id: int,
    payload: WebPushSubscriptionPayload = Depends(_web_push_subscription_payload),
    db: Session = Depends(get_db),
):
    try:
        return save_subscription(merchant_id=merchant_id, payload=payload, db=db)
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.delete("/merchants/{merchant_id}/push-subscriptions")
def delete_web_push_subscription(
    merchant_id: int,
    payload: WebPushUnsubscribePayload,
    db: Session = Depends(get_db),
):
    apply_rls_context(db, merchant_id=merchant_id)
    row = (
        db.query(WebPushSubscription)
        .filter(
            WebPushSubscription.merchant_id == merchant_id,
            WebPushSubscription.endpoint == str(payload.endpoint),
        )
        .first()
    )
    if row is not None:
        row.is_active = False
        db.commit()
    return {"active": False}
