from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import require_pwa_merchant
from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.shop import Shop
from app.services.shop_timezone import configure, supported_zones


router = APIRouter(prefix="/settings", tags=["pwa-settings"])


BusinessType = Literal[
    "general_retail",
    "grocery",
    "pharmacy",
    "restaurant_bar",
    "fashion",
    "beauty",
    "hardware",
    "electronics",
    "other",
]


class CommerceSettingsRead(BaseModel):
    business_timezone: str | None = None
    shop_country_code: str | None = None
    shop_name: str | None
    business_type: str
    country_code: str | None
    whatsapp_number: str
    active_shop_id: int
    active_shop_name: str
    active_shop_address: str | None
    currency_code: str
    role: str | None


class TimezoneUpdate(BaseModel):
    shop_id: int = Field(gt=0)
    business_timezone: str = Field(max_length=80)
    confirmed: bool
    previous_timezone: str | None
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    previous_country_code: str | None = None


class CommerceSettingsUpdate(BaseModel):
    business_timezone: str | None = Field(default=None, max_length=80)
    timezone_confirmed: bool = False
    previous_timezone: str | None = None
    shop_id: int | None = None
    shop_country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    previous_country_code: str | None = None
    shop_name: str = Field(min_length=1, max_length=150)
    business_type: BusinessType
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    active_shop_address: str | None = Field(default=None, max_length=255)


def _active_shop(db: Session, merchant: Merchant) -> Shop:
    shop_id = db.info.get("pwa_shop_id") or db.info.get("resolved_shop_id")

    if shop_id is None:
        raise HTTPException(
            status_code=409,
            detail="Sélectionne une boutique avant d'ouvrir les paramètres.",
        )

    shop = (
        db.query(Shop)
        .filter(
            Shop.id == int(shop_id),
            Shop.merchant_id == merchant.id,
            Shop.is_active.is_(True),
        )
        .with_for_update()
        .populate_existing()
        .first()
    )

    if shop is None:
        raise HTTPException(
            status_code=404,
            detail="Boutique active introuvable.",
        )

    return shop


def _serialize(
    merchant: Merchant,
    shop: Shop,
    db: Session,
) -> CommerceSettingsRead:
    return CommerceSettingsRead(
        business_timezone=shop.business_timezone,
        shop_country_code=shop.country_code,
        shop_name=merchant.shop_name,
        business_type=merchant.business_type or "general_retail",
        country_code=(merchant.country_code.upper() if merchant.country_code else None),
        whatsapp_number=merchant.whatsapp_number,
        active_shop_id=shop.id,
        active_shop_name=shop.name,
        active_shop_address=shop.address,
        currency_code=shop.currency_code,
        role=db.info.get("pwa_role"),
    )


@router.get("/commerce", response_model=CommerceSettingsRead)
def get_commerce_settings(
    merchant: Merchant = Depends(require_pwa_merchant),
    db: Session = Depends(get_db),
):
    shop = _active_shop(db, merchant)
    return _serialize(merchant, shop, db)


@router.patch("/commerce", response_model=CommerceSettingsRead)
def update_commerce_settings(
    payload: CommerceSettingsUpdate,
    merchant: Merchant = Depends(require_pwa_merchant),
    db: Session = Depends(get_db),
):
    role = str(db.info.get("pwa_role") or "").upper()

    if role not in {"OWNER", "MANAGER"}:
        raise HTTPException(
            status_code=403,
            detail="Seul le propriétaire ou le manager peut modifier les paramètres.",
        )

    shop = _active_shop(db, merchant)

    if payload.business_timezone is not None:
        if role not in {"OWNER", "MANAGER"}:
            raise HTTPException(403, "Le propriétaire ou le manager doit confirmer le fuseau.")
        if payload.shop_id != shop.id:
            raise HTTPException(409, "Boutique différente : rechargez les paramètres.")
        configure(db, shop, payload.business_timezone, payload.timezone_confirmed,
                  payload.previous_timezone, db.info.get("pwa_user_id"),
                  payload.shop_country_code, payload.previous_country_code)
    merchant.shop_name = payload.shop_name.strip()
    merchant.business_type = payload.business_type
    merchant.country_code = (
        payload.country_code.strip().upper()
        if payload.country_code
        else None
    )

    address = (payload.active_shop_address or "").strip()
    shop.address = address or None

    db.commit()
    db.refresh(merchant)
    db.refresh(shop)

    return _serialize(merchant, shop, db)


@router.get("/timezones")
def timezones(merchant: Merchant = Depends(require_pwa_merchant)):
    return {"timezones": supported_zones()}


@router.patch("/commerce/timezone", response_model=CommerceSettingsRead)
def update_timezone(payload: TimezoneUpdate,
                    merchant: Merchant = Depends(require_pwa_merchant),
                    db: Session = Depends(get_db)):
    if str(db.info.get("pwa_role") or "").upper() not in {"OWNER", "MANAGER"}:
        raise HTTPException(403, "Le propriétaire ou le manager doit confirmer le fuseau.")
    shop = _active_shop(db, merchant)
    if shop.id != payload.shop_id:
        raise HTTPException(409, "Boutique différente : rechargez la configuration.")
    configure(db, shop, payload.business_timezone, payload.confirmed,
              payload.previous_timezone, db.info.get("pwa_user_id"),
              payload.country_code, payload.previous_country_code)
    db.commit()
    return _serialize(merchant, shop, db)
