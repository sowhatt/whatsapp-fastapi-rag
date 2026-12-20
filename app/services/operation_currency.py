"""Capture the configured operation currency; never backfill or convert history."""
from app.models.shop import Shop
from app.services.shop_context_service import get_current_shop_id
from app.db.tenant import get_current_merchant

def operation_currency(db):
    """Devise de la boutique courante ; à défaut celle de la première boutique du commerce, sinon XOF.

    Ne renvoie jamais vide : une opération sans devise rend les chiffres de l'Accueil « non qualifiés ».
    """
    merchant=get_current_merchant(db)
    shop=get_current_shop_id(db)
    if shop is not None:
        code=db.query(Shop.currency_code).filter(Shop.id==shop,Shop.merchant_id==merchant).scalar()
        if code:return code
    code=db.query(Shop.currency_code).filter(Shop.merchant_id==merchant).order_by(Shop.id).limit(1).scalar() if merchant is not None else None
    return code or "XOF"
