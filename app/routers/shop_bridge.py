"""Passerelle Whatzabi Shop -> Online : le propriétaire connecté à Shop ouvre sa boutique sans passer par l'admin.

Appelée uniquement de serveur à serveur. Shop a déjà vérifié la personne et son rôle ; Online ne fait
confiance qu'à la clé partagée. Sans ONLINE_SHOP_BRIDGE_KEY (32 caractères au moins), la passerelle n'existe pas.
"""
import os
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domains.core.public.service_desk import merchant_trade, services_of
from app.domains.online.internal.catalog_service import publish_product
from app.domains.online.internal.models import OnlineStore
from app.domains.online.internal.store_service import available_store_slug, get_or_create_store
from app.merchant.identity import expected_origin
from app.merchant.session_service import issue_login_link
from app.models.merchant import Merchant
from app.models.shop import Shop
from app.services.subscription_access_service import evaluate_subscription_access

LINK_TTL = timedelta(minutes=2)


def require_bridge_key(x_shop_bridge_key: str = Header(default="", alias="X-Shop-Bridge-Key")) -> None:
    expected = os.getenv("ONLINE_SHOP_BRIDGE_KEY", "")
    if len(expected) < 32:
        raise HTTPException(404, "Not Found")
    if not secrets.compare_digest(x_shop_bridge_key.encode(), expected.encode()):
        raise HTTPException(403, "Accès refusé")


router = APIRouter(prefix="/shop-bridge", tags=["shop-bridge"], include_in_schema=False,
                   dependencies=[Depends(require_bridge_key)])


class BridgePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_id: int = Field(ge=1)


class AccessPayload(BridgePayload):
    # Ouvrir une boutique la rend visible par son adresse : il faut le demander explicitement.
    create: bool = False


def _merchant(merchant_id: int, db: Session) -> Merchant:
    merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first()
    if merchant is None:
        raise HTTPException(404, "Commerçant introuvable.")
    if not evaluate_subscription_access(merchant).allowed:
        raise HTTPException(403, "Abonnement inactif.")
    return merchant


def _store(merchant_id: int, db: Session) -> OnlineStore | None:
    return db.query(OnlineStore).filter(OnlineStore.merchant_id == merchant_id).first()


def _fill_service_store(merchant: Merchant, store: OnlineStore, db: Session) -> None:
    """Un métier de service ouvre sa page complète : ses prestations y sont, avec leur prix et l'agenda."""
    if merchant_trade(merchant_id=merchant.id, db=db) is None:
        return
    shops = db.query(Shop.address).filter(Shop.merchant_id == merchant.id, Shop.is_active.is_(True)).all()
    if len(shops) == 1 and shops[0][0] and not store.address:
        store.address = shops[0][0][:300]
        db.commit()
    for product_id, info in services_of(merchant_id=merchant.id, db=db).items():
        if info.is_quote_line:
            continue
        try:
            publish_product(merchant_id=merchant.id, product_id=product_id, db=db)
        except ValueError:  # prestation retirée du catalogue
            db.rollback()


def _view(merchant: Merchant, store: OnlineStore | None, request: Request, db: Session) -> dict:
    name = store.display_name if store else (merchant.shop_name or "Ma boutique")
    slug = store.slug if store else available_store_slug(merchant_id=merchant.id, name=name, db=db)
    return {"exists": store is not None, "is_active": bool(store and store.is_active),
            "display_name": name, "public_url": f"{expected_origin(request)}/shop/{slug}"}


@router.post("/status")
def status(payload: BridgePayload, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    merchant = _merchant(payload.merchant_id, db)
    return _view(merchant, _store(merchant.id, db), request, db)


@router.post("/access")
def access(payload: AccessPayload, request: Request, response: Response, db: Session = Depends(get_db)):
    """Lien de connexion immédiat (une fois, deux minutes). Une boutique mise hors ligne le reste."""
    response.headers["Cache-Control"] = "no-store"
    merchant = _merchant(payload.merchant_id, db)
    store = _store(merchant.id, db)
    if store is None:
        if not payload.create:
            raise HTTPException(409, "Boutique en ligne pas encore ouverte.")
        merchant_id = merchant.id
        slug = available_store_slug(merchant_id=merchant_id, name=merchant.shop_name or "Ma boutique", db=db)
        try:
            store = get_or_create_store(merchant_id=merchant_id, db=db, slug=slug)
            _fill_service_store(merchant, store, db)
        except IntegrityError:  # deux appuis en même temps : l'autre demande a déjà ouvert la boutique
            db.rollback()
            merchant, store = _merchant(merchant_id, db), _store(merchant_id, db)
            if store is None:
                raise HTTPException(409, "Réessayez dans un instant.") from None
    view = _view(merchant, store, request, db)
    secret, _ = issue_login_link(merchant_id=merchant.id, db=db, created_by="shop", ttl=LINK_TTL)
    return {**view, "login_url": f"{expected_origin(request)}/merchant/connexion?t={secret}&depuis=shop"}
