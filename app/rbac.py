from collections.abc import Callable

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "OWNER": frozenset({"*"}),
    "MANAGER": frozenset({
        "sale.create", "sale.cancel", "sale.read", "sale.backdate",
        "sale.price_override", "stock.read", "stock.adjust",
        "product.read", "product.create", "product.update", "customer.read",
        "customer.create", "payment.create", "report.read", "staff.read",
        "supplier.read", "supplier.create", "purchase.read", "purchase.create",
        "purchase.cancel", "purchase.backdate", "supplier_payment.create",
        "product.price", "product.barcode", "settings.update", "currency.update",
        "expense.create", "cash.open", "cash.close", "stock.count",
        "tab.use", "tab.manage",
    }),
    "SELLER": frozenset({
        "sale.create", "sale.read", "stock.read", "product.read",
        "customer.read", "customer.create", "payment.create",
        "cash.open", "cash.close", "stock.count", "tab.use",
    }),
    "STOCK_MANAGER": frozenset({
        "stock.read", "stock.adjust", "product.read", "product.create", "product.update",
        "product.barcode", "stock.count",
        "supplier.read", "purchase.read", "purchase.create",
    }),
    "ACCOUNTANT": frozenset({
        "sale.read", "stock.read", "product.read", "customer.read", "report.read",
        "supplier.read", "purchase.read", "supplier_payment.create",
    }),
}


def has_permission(role: str | None, permission: str) -> bool:
    if not role:
        return False
    permissions = ROLE_PERMISSIONS.get(role.upper(), frozenset())
    return "*" in permissions or permission in permissions


def require_permission(permission: str) -> Callable:
    """Require a permission for authenticated PWA staff requests.

    Internal/admin and legacy merchant flows do not carry ``pwa_user_id`` in
    the SQLAlchemy session, so they keep their historical behavior. Staff PWA
    requests are always checked against the effective role resolved from the
    current shop context by ``require_pwa_merchant``.
    """

    def checker(db: Session = Depends(get_db)) -> None:
        user_id = db.info.get("pwa_user_id")
        if user_id is None:
            return

        role = db.info.get("pwa_role")
        if not has_permission(role, permission):
            raise HTTPException(
                status_code=403,
                detail=f"Permission requise : {permission}",
            )

    return checker


def current_role(db: Session) -> str | None:
    """Rôle PWA effectif, ou None pour les flux internes/legacy (non PWA)."""
    if db.info.get("pwa_user_id") is None:
        return None
    return (db.info.get("pwa_role") or "").upper() or None


def current_has_permission(db: Session, permission: str) -> bool:
    """Comme require_permission, mais utilisable dans le corps d'une route.

    Les flux internes/legacy (sans pwa_user_id) conservent leur comportement
    historique : toutes les permissions leur sont accordées.
    """
    if db.info.get("pwa_user_id") is None:
        return True
    return has_permission(db.info.get("pwa_role"), permission)


def is_owner_or_internal(db: Session) -> bool:
    if db.info.get("pwa_user_id") is None:
        return True
    return current_role(db) == "OWNER"
