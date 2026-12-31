from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    _effective_shop_role,
    create_access_token,
    require_pwa_merchant,
    verify_password,
)
from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.shop import Shop
from app.models.user_phone import UserPhone
from app.models.user_shop_membership import UserShopMembership
from app.services.pwa_apps import services_css, services_page
from app.services.merchant_service import _find_user_phone, phone_lookup_candidates
from app.services.subscription_access_service import evaluate_subscription_access
from app.services.activation_invitation_service import (
    ActivationInvitationError,
    activate_invitation,
)

router = APIRouter(prefix="/auth", tags=["auth"])
PWA_DIR = Path(__file__).resolve().parent.parent / "pwa"


class LoginPayload(BaseModel):
    whatsapp_number: str = Field(min_length=5, max_length=30)
    password: str = Field(min_length=8, max_length=200)


class ActivationPayload(BaseModel):
    token: str = Field(min_length=20, max_length=500)
    password: str = Field(min_length=8, max_length=200)


class MerchantRead(BaseModel):
    id: int
    whatsapp_number: str
    shop_name: str | None
    subscription_status: str
    user_id: int | None = None
    user_name: str | None = None
    shop_id: int | None = None
    active_shop_name: str | None = None
    role: str | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    merchant: MerchantRead


class ShopRead(BaseModel):
    id: int
    name: str
    code: str
    role: str
    is_active: bool


class SelectShopPayload(BaseModel):
    shop_id: int = Field(gt=0)


class SelectShopResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    merchant: MerchantRead


@router.get("/app", include_in_schema=False)
def pwa_app():
    return FileResponse(PWA_DIR / "index.html", media_type="text/html")


@router.get("/metiers", include_in_schema=False)
def pwa_services_app():
    """Whatzabi Service : mêmes compte, boutique et stock ; nom, icône, couleur et accueil à part."""
    return HTMLResponse(services_page(), headers={"Cache-Control": "no-cache"})


@router.get("/metiers.webmanifest", include_in_schema=False)
def pwa_services_manifest():
    return FileResponse(PWA_DIR / "metiers.webmanifest", media_type="application/manifest+json")


@router.get("/metiers-icon.svg", include_in_schema=False)
def pwa_services_icon():
    return FileResponse(PWA_DIR / "metiers-icon.svg", media_type="image/svg+xml")


@router.get("/metiers-icon.png", include_in_schema=False)
def pwa_services_touch_icon():
    return FileResponse(PWA_DIR / "metiers-icon.png", media_type="image/png")


@router.get("/metiers.js", include_in_schema=False)
def pwa_services_js():
    return FileResponse(PWA_DIR / "metiers.js", media_type="application/javascript")


@router.get("/styles.css", include_in_schema=False)
def pwa_styles(app: str | None = None):
    if app == "metiers":
        return Response(services_css("styles.css"), media_type="text/css")
    return FileResponse(PWA_DIR / "styles.css", media_type="text/css")


@router.get("/app.js", include_in_schema=False)
def pwa_script():
    return FileResponse(PWA_DIR / "app.js", media_type="application/javascript")



@router.get("/quick-auth.js", include_in_schema=False)
def pwa_quick_script():
    return FileResponse(PWA_DIR / "quick-auth.js", media_type="application/javascript")


@router.get("/unit-picker.js", include_in_schema=False)
def pwa_unit_picker_script():
    return FileResponse(PWA_DIR / "unit-picker.js", media_type="application/javascript")


@router.get("/labels.js", include_in_schema=False)
def pwa_labels_script():
    return FileResponse(PWA_DIR / "labels.js", media_type="application/javascript")


@router.get("/onboarding.js", include_in_schema=False)
def pwa_onboarding_script():
    return FileResponse(PWA_DIR / "onboarding.js", media_type="application/javascript")


@router.get("/product-categories.js", include_in_schema=False)
def pwa_product_categories_script():
    return FileResponse(PWA_DIR / "product-categories.js", media_type="application/javascript")


@router.get("/customer-statement.js", include_in_schema=False)
def pwa_customer_statement_script():
    return FileResponse(PWA_DIR / "customer-statement.js", media_type="application/javascript")


@router.get("/categories.js", include_in_schema=False)
def pwa_categories_script():
    return FileResponse(PWA_DIR / "categories.js", media_type="application/javascript")


@router.get("/calculator.js", include_in_schema=False)
def pwa_calculator_script():
    return FileResponse(PWA_DIR / "calculator.js", media_type="application/javascript")


@router.get("/passkeys.js", include_in_schema=False)
def pwa_passkeys_script():
    return FileResponse(PWA_DIR / "passkeys.js", media_type="application/javascript")



@router.get("/offline-sales.js", include_in_schema=False)
def pwa_offline_sales_script():
    return FileResponse(
        PWA_DIR / "offline-sales.js",
        media_type="application/javascript",
    )


@router.get("/smart-catalog.js", include_in_schema=False)
def pwa_smart_catalog_script():
    return FileResponse(
        PWA_DIR / "smart-catalog.js",
        media_type="application/javascript",
    )

@router.get("/express-sale.js", include_in_schema=False)
def pwa_express_sale_script():
    return FileResponse(
        PWA_DIR / "express-sale.js",
        media_type="application/javascript",
    )


@router.get("/express-sale.css", include_in_schema=False)
def pwa_express_sale_styles(app: str | None = None):
    if app == "metiers":
        return Response(services_css("express-sale.css"), media_type="text/css")
    return FileResponse(
        PWA_DIR / "express-sale.css",
        media_type="text/css",
    )


@router.get("/purchases.js", include_in_schema=False)
def pwa_purchases_script():
    return FileResponse(
        PWA_DIR / "purchases.js",
        media_type="application/javascript",
    )


@router.get("/price-requests.js", include_in_schema=False)
def pwa_price_requests_script():
    return FileResponse(
        PWA_DIR / "price-requests.js",
        media_type="application/javascript",
    )


@router.get("/push.js", include_in_schema=False)
def pwa_push_script():
    return FileResponse(
        PWA_DIR / "push.js",
        media_type="application/javascript",
    )


@router.get("/price-changes.js", include_in_schema=False)
def pwa_price_changes_script():
    return FileResponse(
        PWA_DIR / "price-changes.js",
        media_type="application/javascript",
    )


@router.get("/team.js", include_in_schema=False)
def pwa_team_script():
    return FileResponse(
        PWA_DIR / "team.js",
        media_type="application/javascript",
    )


@router.get("/cash-register.js", include_in_schema=False)
def pwa_cash_register_script():
    return FileResponse(
        PWA_DIR / "cash-register.js",
        media_type="application/javascript",
    )


@router.get("/inventory.js", include_in_schema=False)
def pwa_inventory_script():
    return FileResponse(
        PWA_DIR / "inventory.js",
        media_type="application/javascript",
    )


@router.get("/offline-start.js", include_in_schema=False)
def pwa_offline_start_script():
    return FileResponse(
        PWA_DIR / "offline-start.js",
        media_type="application/javascript",
    )


@router.get("/pending-sales.js", include_in_schema=False)
def pwa_pending_sales_script():
    return FileResponse(
        PWA_DIR / "pending-sales.js",
        media_type="application/javascript",
    )


@router.get("/retail.js", include_in_schema=False)
def pwa_retail_script():
    return FileResponse(
        PWA_DIR / "retail.js",
        media_type="application/javascript",
    )


@router.get("/activity.js", include_in_schema=False)
def pwa_activity_script():
    return FileResponse(
        PWA_DIR / "activity.js",
        media_type="application/javascript",
    )


@router.get("/services.js", include_in_schema=False)
def pwa_services_script():
    return FileResponse(PWA_DIR / "services.js", media_type="application/javascript")


@router.get("/agenda.js", include_in_schema=False)
def pwa_agenda_script():
    return FileResponse(PWA_DIR / "agenda.js", media_type="application/javascript")


@router.get("/deliveries.js", include_in_schema=False)
def pwa_deliveries_javascript():
    return FileResponse(PWA_DIR / "deliveries.js", media_type="application/javascript")


@router.get("/measures.js", include_in_schema=False)
def pwa_measures_javascript():
    return FileResponse(PWA_DIR / "measures.js", media_type="application/javascript")


@router.get("/location.js", include_in_schema=False)
def pwa_location_javascript():
    return FileResponse(PWA_DIR / "location.js", media_type="application/javascript")


@router.get("/quotes.js", include_in_schema=False)
def pwa_quotes_script():
    return FileResponse(PWA_DIR / "quotes.js", media_type="application/javascript")


@router.get("/online-shop.js", include_in_schema=False)
def pwa_online_shop_script():
    return FileResponse(PWA_DIR / "online-shop.js", media_type="application/javascript")


@router.get("/manifest.webmanifest", include_in_schema=False)
def pwa_manifest():
    return FileResponse(PWA_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@router.get("/sw.js", include_in_schema=False)
def pwa_service_worker():
    return FileResponse(
        PWA_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/auth/", "Cache-Control": "no-store"},
    )


@router.get("/icon.svg", include_in_schema=False)
def pwa_icon():
    return FileResponse(PWA_DIR / "icon.svg", media_type="image/svg+xml")


def _context_names(db: Session, user_id: int | None, shop_id: int | None):
    user_name = None
    active_shop_name = None

    if user_id is not None:
        user = db.query(MerchantUser).filter(MerchantUser.id == user_id).first()
        if user is not None:
            user_name = user.full_name

    if shop_id is not None:
        shop = db.query(Shop).filter(Shop.id == shop_id, Shop.is_active.is_(True)).first()
        if shop is not None:
            active_shop_name = shop.name

    return user_name, active_shop_name


def _merchant_read(
    db: Session,
    merchant: Merchant,
    *,
    user_id: int | None,
    shop_id: int | None,
    role: str | None,
    whatsapp_number: str | None = None,
) -> MerchantRead:
    user_name, active_shop_name = _context_names(db, user_id, shop_id)
    return MerchantRead(
        id=merchant.id,
        whatsapp_number=whatsapp_number or merchant.whatsapp_number,
        shop_name=merchant.shop_name,
        subscription_status=merchant.subscription_status,
        user_id=user_id,
        user_name=user_name,
        shop_id=shop_id,
        active_shop_name=active_shop_name,
        role=role,
    )


def _accessible_shops(db: Session, merchant_id: int, user: MerchantUser) -> list[ShopRead]:
    access: dict[int, str] = {}

    memberships = (
        db.query(UserShopMembership, Shop)
        .join(Shop, Shop.id == UserShopMembership.shop_id)
        .filter(
            UserShopMembership.user_id == user.id,
            UserShopMembership.is_active.is_(True),
            Shop.merchant_id == merchant_id,
            Shop.is_active.is_(True),
        )
        .all()
    )
    shops: dict[int, Shop] = {}
    for membership, shop in memberships:
        access[shop.id] = membership.role or user.role
        shops[shop.id] = shop

    direct_shops = (
        db.query(UserPhone, Shop)
        .join(Shop, Shop.id == UserPhone.shop_id)
        .filter(
            UserPhone.merchant_id == merchant_id,
            UserPhone.user_id == user.id,
            UserPhone.is_active.is_(True),
            UserPhone.shop_id.is_not(None),
            Shop.merchant_id == merchant_id,
            Shop.is_active.is_(True),
        )
        .all()
    )
    for _phone, shop in direct_shops:
        shops.setdefault(shop.id, shop)
        access.setdefault(shop.id, user.role)

    return [
        ShopRead(
            id=shop.id,
            name=shop.name,
            code=shop.code,
            role=access[shop.id],
            is_active=shop.is_active,
        )
        for shop in sorted(shops.values(), key=lambda item: (item.name.lower(), item.id))
    ]


@router.post("/activate")
def activate_account(
    payload: ActivationPayload,
    db: Session = Depends(get_db),
):
    try:
        result = activate_invitation(
            db,
            token=payload.token,
            password=payload.password,
        )

        db.commit()

        return {
            "activated": True,
            "merchant_id": result.merchant.id,
            "user_id": result.user.id,
        }

    except ActivationInvitationError as exc:
        db.rollback()

        status_code = 410 if exc.code in {
            "invitation_expired",
            "invitation_used",
            "invitation_revoked",
        } else 400

        raise HTTPException(
            status_code=status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        )

    except Exception:
        db.rollback()
        raise


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginPayload, db: Session = Depends(get_db)):
    candidates = phone_lookup_candidates(payload.whatsapp_number)
    phone = _find_user_phone(payload.whatsapp_number, db)

    user = None
    merchant = None
    shop_id = None
    role = None

    if phone is not None:
        user = (
            db.query(MerchantUser)
            .filter(MerchantUser.id == phone.user_id, MerchantUser.merchant_id == phone.merchant_id,
                MerchantUser.is_active.is_(True))
            .first()
        )
        if user is not None:
            merchant = db.query(Merchant).filter(Merchant.id == phone.merchant_id).first()
            shop_id = phone.shop_id
            role = user.role
            valid_password = verify_password(payload.password, user.password_hash)
            if merchant is not None and shop_id is not None:
                role = _effective_shop_role(
                    db,
                    merchant_id=merchant.id,
                    user=user,
                    shop_id=shop_id,
                )
        else:
            valid_password = False
    else:
        merchant = db.query(Merchant).filter(Merchant.whatsapp_number.in_(candidates)).first()
        valid_password = bool(merchant) and verify_password(
            payload.password, merchant.password_hash if merchant else None
        )

    if merchant is None or not valid_password:
        raise HTTPException(status_code=401, detail="Identifiants invalides")

    access = evaluate_subscription_access(merchant)
    if not access.allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "code": access.reason,
                "subscription_status": access.status,
            },
        )

    user_id = user.id if user is not None else None

    return LoginResponse(
        access_token=create_access_token(
            merchant, user_id=user_id, shop_id=shop_id, role=role
        ),
        merchant=_merchant_read(
            db,
            merchant,
            user_id=user_id,
            shop_id=shop_id,
            role=role,
            whatsapp_number=payload.whatsapp_number.strip(),
        ),
    )


@router.get("/me", response_model=MerchantRead)
def me(merchant: Merchant = Depends(require_pwa_merchant), db: Session = Depends(get_db)):
    return _merchant_read(
        db,
        merchant,
        user_id=db.info.get("pwa_user_id"),
        shop_id=db.info.get("pwa_shop_id"),
        role=db.info.get("pwa_role"),
    )


@router.get("/shops", response_model=list[ShopRead])
def list_accessible_shops(
    merchant: Merchant = Depends(require_pwa_merchant),
    db: Session = Depends(get_db),
):
    user_id = db.info.get("pwa_user_id")
    if user_id is None:
        return []

    user = (
        db.query(MerchantUser)
        .filter(
            MerchantUser.id == user_id,
            MerchantUser.merchant_id == merchant.id,
            MerchantUser.is_active.is_(True),
        )
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Utilisateur inactif ou introuvable")
    return _accessible_shops(db, merchant.id, user)


@router.post("/select-shop", response_model=SelectShopResponse)
def select_shop(
    payload: SelectShopPayload,
    merchant: Merchant = Depends(require_pwa_merchant),
    db: Session = Depends(get_db),
):
    user_id = db.info.get("pwa_user_id")
    if user_id is None:
        raise HTTPException(status_code=403, detail="Compte utilisateur requis")

    user = (
        db.query(MerchantUser)
        .filter(
            MerchantUser.id == user_id,
            MerchantUser.merchant_id == merchant.id,
            MerchantUser.is_active.is_(True),
        )
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Utilisateur inactif ou introuvable")

    role = _effective_shop_role(
        db,
        merchant_id=merchant.id,
        user=user,
        shop_id=payload.shop_id,
    )

    return SelectShopResponse(
        access_token=create_access_token(
            merchant,
            user_id=user.id,
            shop_id=payload.shop_id,
            role=role,
            passkey_id=db.info.get("pwa_passkey_id"),
            pin_session_id=db.info.get("pwa_pin_session_id"),
            device_id=db.info.get("pwa_device_id"),
            auth_expires_at=(db.info.get("pwa_auth_expires_at")
                if db.info.get("pwa_passkey_id") or db.info.get("pwa_pin_session_id") else None),
            auth_time=db.info.get("pwa_auth_time"),
        ),
        merchant=_merchant_read(
            db,
            merchant,
            user_id=user.id,
            shop_id=payload.shop_id,
            role=role,
        ),
    )


@router.get("/activation", include_in_schema=False)
def activation_page():
    from fastapi.responses import Response

    html = (PWA_DIR / "activation.html").read_text(encoding="utf-8")
    return Response(
        content=html,
        media_type="text/html",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )
