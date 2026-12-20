"""Abonnement aux notifications push de l'appareil."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.push_subscription import PushSubscription
from app.rbac import current_role
from app.services import push as push_service

router = APIRouter(prefix="/push", tags=["PWA notifications"])


class Keys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=255)
    auth: str = Field(min_length=4, max_length=255)


class SubscribePayload(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: Keys
    user_agent: str | None = Field(default=None, max_length=200)


class UnsubscribePayload(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


@router.get("/public-key")
def get_public_key():
    key = push_service.public_key()
    return {"enabled": push_service.enabled(), "public_key": key if push_service.enabled() else None}


@router.post("/subscribe", status_code=201)
def subscribe(payload: SubscribePayload, db: Session = Depends(get_db)):
    if not push_service.enabled():
        raise HTTPException(status_code=503, detail="Les notifications ne sont pas encore activées sur le serveur.")
    if not payload.endpoint.startswith("https://"):
        raise HTTPException(status_code=400, detail="Abonnement invalide.")
    merchant_id = get_current_merchant(db)
    user_id = db.info.get("pwa_user_id")
    role = current_role(db) or "OWNER"
    sub = db.query(PushSubscription).filter(PushSubscription.endpoint == payload.endpoint).first()
    if sub is None:
        sub = PushSubscription(endpoint=payload.endpoint, created_at=datetime.utcnow())
        db.add(sub)
    sub.merchant_id = merchant_id
    sub.user_id = user_id
    sub.role = role
    sub.p256dh = payload.keys.p256dh
    sub.auth = payload.keys.auth
    sub.user_agent = (payload.user_agent or "")[:200] or None
    sub.failures = 0
    db.commit()
    return {"subscribed": True}


@router.post("/unsubscribe")
def unsubscribe(payload: UnsubscribePayload, db: Session = Depends(get_db)):
    sub = (
        db.query(PushSubscription)
        .filter(PushSubscription.endpoint == payload.endpoint,
                PushSubscription.merchant_id == get_current_merchant(db))
        .first()
    )
    if sub is not None:
        db.delete(sub)
        db.commit()
    return {"subscribed": False}


@router.post("/test")
def send_test(db: Session = Depends(get_db)):
    """Envoie une notification d'essai aux appareils de l'utilisateur courant."""
    if not push_service.enabled():
        raise HTTPException(status_code=503, detail="Les notifications ne sont pas encore activées sur le serveur.")
    q = db.query(PushSubscription).filter(PushSubscription.merchant_id == get_current_merchant(db))
    user_id = db.info.get("pwa_user_id")
    if user_id is not None:
        q = q.filter(PushSubscription.user_id == user_id)
    sent = push_service.send_to_subscriptions(
        db, q.all(),
        {"title": "Whatzabi", "body": "Les notifications fonctionnent sur cet appareil.", "url": "/auth/app", "tag": "test"},
    )
    return {"sent": sent}


@router.get("/digest")
def get_digest(db: Session = Depends(get_db)):
    """Bilan du jour (heure locale) de la boutique active : affiché au clic sur la notification de 19h."""
    from datetime import datetime, timezone

    from app.models.shop import Shop
    from app.services import push_digest
    from app.services.shop_context_service import get_current_shop_id

    shop_id = get_current_shop_id(db)
    shop = db.query(Shop).filter(Shop.id == shop_id, Shop.merchant_id == get_current_merchant(db)).first() if shop_id else None
    if shop is None:
        raise HTTPException(status_code=404, detail="Boutique introuvable.")
    local_day = datetime.now(timezone.utc).astimezone(push_digest.shop_tz(shop)).date()
    data = push_digest.build_digest(db, shop, local_day)
    return {"title": data["title"], "date": data["date"], "lines": data["lines"]}
