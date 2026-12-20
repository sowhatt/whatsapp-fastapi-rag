from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models.activation_invitation import ActivationInvitation
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.shop import Shop
from app.models.user_phone import UserPhone
from app.models.user_shop_membership import UserShopMembership
from app.services.merchant_service import normalize_whatsapp_number
from app.services.plans import plan_label, team_limit


PILOT_STAFF_ROLES = {"MANAGER", "SELLER"}


class StaffManagementError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class StaffCreationResult:
    user: MerchantUser
    phone: UserPhone
    membership: UserShopMembership
    shop: Shop


def create_staff_member(
    db: Session,
    *,
    merchant_id: int,
    shop_id: int,
    full_name: str,
    phone_number: str,
    password: str,
    role: str,
) -> StaffCreationResult:
    full_name = full_name.strip()
    role = role.strip().upper()

    if not full_name:
        raise StaffManagementError("invalid_name", "Le nom est obligatoire.")

    if role not in PILOT_STAFF_ROLES:
        raise StaffManagementError(
            "invalid_role",
            "Le rôle doit être MANAGER ou SELLER.",
        )

    normalized_phone = normalize_whatsapp_number(phone_number)
    if not normalized_phone:
        raise StaffManagementError(
            "invalid_phone",
            "Le numéro de téléphone est invalide.",
        )

    shop = (
        db.query(Shop)
        .filter(
            Shop.id == shop_id,
            Shop.merchant_id == merchant_id,
            Shop.is_active.is_(True),
        )
        .first()
    )
    if shop is None:
        raise StaffManagementError(
            "shop_not_found",
            "Boutique introuvable ou inactive.",
        )

    duplicate_phone = (
        db.query(UserPhone)
        .filter(UserPhone.phone_number == normalized_phone)
        .first()
    )
    if duplicate_phone is not None:
        raise StaffManagementError(
            "phone_already_used",
            "Ce numéro est déjà utilisé.",
        )

    user = MerchantUser(
        merchant_id=merchant_id,
        full_name=full_name,
        role=role,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    phone = UserPhone(
        merchant_id=merchant_id,
        user_id=user.id,
        shop_id=shop.id,
        phone_number=normalized_phone,
        is_primary=True,
        is_active=True,
    )
    db.add(phone)

    membership = UserShopMembership(
        user_id=user.id,
        shop_id=shop.id,
        role=role,
        is_active=True,
    )
    db.add(membership)

    db.flush()

    return StaffCreationResult(
        user=user,
        phone=phone,
        membership=membership,
        shop=shop,
    )


def _now_naive():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(tzinfo=None)


def has_open_invitation(db: Session, user_id: int) -> bool:
    return (
        db.query(ActivationInvitation.id)
        .filter(
            ActivationInvitation.user_id == user_id,
            ActivationInvitation.used_at.is_(None),
            ActivationInvitation.revoked_at.is_(None),
            ActivationInvitation.expires_at > _now_naive(),
        )
        .first()
        is not None
    )


def team_usage(db: Session, merchant_id: int) -> int:
    """Membres comptés dans la formule : actifs, ou invités dont le lien est encore valide."""
    users = (
        db.query(MerchantUser)
        .filter(MerchantUser.merchant_id == merchant_id, MerchantUser.role != "OWNER")
        .all()
    )
    return sum(1 for u in users if u.is_active or (u.password_hash is None and has_open_invitation(db, u.id)))


def ensure_team_capacity(db: Session, merchant_id: int) -> None:
    merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first()
    plan = merchant.plan if merchant else "pro"
    limit = team_limit(plan)
    if team_usage(db, merchant_id) >= limit:
        raise StaffManagementError(
            "team_limit_reached",
            f"La formule {plan_label(plan)} permet {limit} membre{'s' if limit > 1 else ''} d'équipe : "
            "passe à une formule supérieure pour en ajouter.",
        )


def invite_staff_member(
    db: Session,
    *,
    merchant_id: int,
    shop_id: int,
    full_name: str,
    phone_number: str,
    role: str,
):
    """Crée un compte inactif et son lien d'activation : l'employé choisit lui-même son mot de passe."""
    import secrets

    from app.services.activation_invitation_service import (
        INVITATION_PURPOSE_STAFF,
        create_activation_invitation,
    )

    ensure_team_capacity(db, merchant_id)
    created = create_staff_member(
        db,
        merchant_id=merchant_id,
        shop_id=shop_id,
        full_name=full_name,
        phone_number=phone_number,
        password=secrets.token_urlsafe(24),  # jamais communiqué : remplacé à l'activation
        role=role,
    )
    created.user.password_hash = None
    created.user.is_active = False
    created.phone.is_active = False
    created.membership.is_active = False
    merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first()
    invitation = create_activation_invitation(
        db, merchant=merchant, user=created.user, phone_number=created.phone.phone_number,
        purpose=INVITATION_PURPOSE_STAFF,
    )
    return created, invitation
