"""Droits des rôles sur le canal conversationnel (WhatsApp).

L'application (PWA) vérifie les droits à chaque requête. Le canal WhatsApp
appelle directement les fonctions métier : sans ce module, aucune vérification
de rôle n'y est faite. Les règles ci-dessous reprennent exactement
``app.rbac.ROLE_PERMISSIONS``.

Un expéditeur historique (numéro du commerce sans utilisateur rattaché) n'a
pas de rôle posé dans la session : il garde l'accès complet d'origine.
"""
from sqlalchemy.orm import Session

from app.rbac import current_has_permission, has_permission


ROLE_LABELS = {
    "OWNER": "Propriétaire",
    "MANAGER": "Gérant",
    "SELLER": "Vendeur",
    "STOCK_MANAGER": "Magasinier",
    "ACCOUNTANT": "Comptable",
}

# Type d'action de l'assistant -> permission requise.
ACTION_PERMISSIONS = {
    "sale": "sale.create",
    "payment": "payment.create",
    "purchase": "purchase.create",
    "supplier_payment": "supplier_payment.create",
    "expense": "expense.create",
    "catalog_create": "product.create",
    "catalog_update_price": "product.price",
    "catalog_update_purchase_price": "product.price",
    "catalog_update_stock": "stock.adjust",
    "catalog_update_initial_stock": "stock.adjust",
    "catalog_update_threshold": "product.update",
    "tab_add_item": "sale.create",
    "tab_close": "sale.create",
    "cancel_sale": "sale.cancel",
}

# Famille de question en lecture seule -> permission requise.
READ_FAMILY_PERMISSIONS = {
    "financial": "report.read",
    "forecast": "report.read",
    "adaptive_forecast": "report.read",
    "time": "report.read",
    "advisor": "report.read",
    "inventory": "stock.read",
}


def _role(db: Session) -> str | None:
    value = db.info.get("pwa_role")
    return str(value).upper() if value else None


def _denied_message(db: Session, what: str) -> str:
    role = _role(db)
    label = ROLE_LABELS.get(role or "", "ton rôle")
    return (
        f"⛔ Ton rôle ({label}) ne permet pas {what}.\n"
        "Demande au gérant ou au propriétaire."
    )


def denial_for_permission(db: Session, permission: str, what: str) -> str | None:
    """Message de refus si la permission manque, sinon ``None``."""
    if current_has_permission(db, permission):
        return None
    return _denied_message(db, what)


def denial_for_action(db: Session, action_type: str | None) -> str | None:
    """Message de refus pour une action d'écriture, sinon ``None``.

    Un type inconnu est refusé pour tout expéditeur identifié, sauf s'il a
    tous les droits (propriétaire).
    """
    if db.info.get("pwa_user_id") is None:
        return None
    permission = ACTION_PERMISSIONS.get(str(action_type or ""))
    if permission is None:
        if has_permission(db.info.get("pwa_role"), "*"):
            return None
        return _denied_message(db, "cette action")
    return denial_for_permission(db, permission, "cette action")


def denial_for_read_family(db: Session, family: str | None) -> str | None:
    permission = READ_FAMILY_PERMISSIONS.get(str(family or ""))
    if permission is None:
        # Famille inconnue : on exige le droit de lecture des rapports.
        permission = "report.read"
    return denial_for_permission(db, permission, "de consulter ces chiffres")
