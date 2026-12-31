"""Liste les ventes de commandes Online absentes des chiffres du Shop (lecture seule).

Une vente sans boutique rattachée n'apparaît ni dans les ventes ni dans les chiffres de la
boutique. Ce script ne corrige rien et n'affiche aucune donnée d'acheteur.

    python -B -m scripts.check_online_sales
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.internal.shop_sale_bridge import sale_key
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_operation import ShopOperation


def unattached_sales(db: Session) -> list[tuple[OnlineOrder, Sale]]:
    """Ventes Online sans boutique, chez les commerçants qui ont au moins une boutique."""
    with_shop = {row[0] for row in db.query(Shop.merchant_id).distinct()}
    attached = {row[0] for row in db.query(ShopOperation.entity_id).filter(ShopOperation.entity_type == "sale")}
    found = []
    for order in db.query(OnlineOrder).filter(OnlineOrder.status == "completed").order_by(OnlineOrder.id):
        if order.merchant_id not in with_shop:
            continue
        sale = db.query(Sale).filter(Sale.merchant_id == order.merchant_id,
                                     Sale.offline_sale_id == sale_key(order.id)).first()
        if sale is not None and sale.id not in attached:
            found.append((order, sale))
    return found


def main() -> int:
    import app.online_main  # noqa: F401  (charge tous les modèles, comme le processus réel d'Online)
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rows = unattached_sales(db)
        for order, sale in rows:
            print(f"SANS BOUTIQUE {order.reference} (commerçant {order.merchant_id}, "
                  f"{sale.total_amount} {order.currency}, {sale.status})")
        done = db.query(OnlineOrder).filter(OnlineOrder.status == "completed").count()
        # Le total lu distingue « rien à signaler » de « rien de lisible ».
        print(f"{len(rows)} vente(s) Online absente(s) des chiffres du Shop, sur {done} commande(s) terminée(s).")
    finally:
        db.rollback()
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
