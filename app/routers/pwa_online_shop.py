"""« Ma boutique en ligne » : le propriétaire ouvre et gère sa boutique depuis Whatzabi Shop."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth import require_pwa_merchant
from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.rbac import is_owner_or_internal
from app.services import online_shop_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/online-shop", tags=["pwa-online-shop"])


class OnlineShopRead(BaseModel):
    available: bool
    exists: bool = False
    is_active: bool = False
    display_name: str | None = None
    public_url: str | None = None


class OnlineShopAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    create: bool = False


class OnlineShopAccessRead(BaseModel):
    login_url: str


def _is_owner(db: Session, merchant: Merchant) -> bool:
    """La boutique en ligne couvre tout le commerce : être propriétaire d'une seule boutique ne suffit pas."""
    if not is_owner_or_internal(db):
        return False
    user_id = db.info.get("pwa_user_id")
    if user_id is None:
        return True  # ancienne connexion avec le compte du commerce lui-même
    user = db.query(MerchantUser).filter(MerchantUser.id == user_id, MerchantUser.merchant_id == merchant.id).first()
    return user is not None and (user.role or "").upper() == "OWNER"


def _unavailable(error: online_shop_client.OnlineShopError) -> HTTPException:
    logger.warning("Boutique en ligne indisponible (réponse %s)", error.status)
    return HTTPException(503, "Votre boutique en ligne ne répond pas. Réessayez dans un instant.")


@router.get("", response_model=OnlineShopRead)
def read_online_shop(response: Response, merchant: Merchant = Depends(require_pwa_merchant),
                     db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    if not online_shop_client.enabled() or not _is_owner(db, merchant):
        return OnlineShopRead(available=False)
    try:
        body = online_shop_client.status(merchant.id)
    except online_shop_client.OnlineShopError as error:
        raise _unavailable(error) from None
    return OnlineShopRead(available=True, exists=body.get("exists") is True, is_active=body.get("is_active") is True,
                          display_name=body.get("display_name"), public_url=body.get("public_url"))


@router.post("/access", response_model=OnlineShopAccessRead)
def open_online_shop(payload: OnlineShopAccess, response: Response,
                     merchant: Merchant = Depends(require_pwa_merchant), db: Session = Depends(get_db)):
    """Adresse de connexion à usage unique, valable deux minutes. ``create`` ouvre la boutique la première fois."""
    response.headers["Cache-Control"] = "no-store"
    if not online_shop_client.enabled():
        raise HTTPException(404, "La boutique en ligne n'est pas encore disponible.")
    if not _is_owner(db, merchant):
        raise HTTPException(403, "Seul le propriétaire peut gérer la boutique en ligne.")
    try:
        body = online_shop_client.access(merchant.id, create=payload.create)
    except online_shop_client.OnlineShopError as error:
        if error.status == 409:
            raise HTTPException(409, "Ouvrez d'abord votre boutique en ligne.") from None
        raise _unavailable(error) from None
    return OnlineShopAccessRead(login_url=body["login_url"])
