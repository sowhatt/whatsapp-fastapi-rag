"""Crée la vente Shop des commandes Online déjà « completed » qui n'en ont pas.

À lancer UNE fois après le déploiement du pont vente (shop_sale_bridge).
Par défaut : simulation (aucune écriture). `--apply` écrit, une transaction par commande.
Idempotent : une commande qui a déjà sa vente est ignorée (et son paiement complété si besoin).

    DATABASE_URL=... python scripts/backfill_online_sales.py            # simulation
    DATABASE_URL=... python scripts/backfill_online_sales.py --apply    # écriture
    ... --merchant-id 2   pour se limiter à un commerçant
"""
from __future__ import annotations

import argparse
import sys

from app.db.session import SessionLocal
from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.internal.shop_sale_bridge import record_order_sale, sale_key
from app.models.sale import Sale


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--merchant-id", type=int)
    args = parser.parse_args()

    db = SessionLocal()
    created = skipped = 0
    try:
        query = db.query(OnlineOrder).filter(OnlineOrder.status == "completed")
        if args.merchant_id:
            query = query.filter(OnlineOrder.merchant_id == args.merchant_id)
        for order in query.order_by(OnlineOrder.id).all():
            has_sale = db.query(Sale.id).filter(
                Sale.merchant_id == order.merchant_id,
                Sale.offline_sale_id == sale_key(order.id),
            ).first() is not None
            if has_sale:
                skipped += 1
                continue
            print(f"{'CRÉE ' if args.apply else 'À CRÉER'} {order.reference} "
                  f"(commerçant {order.merchant_id}, {order.total_amount} {order.currency}, "
                  f"paiement {order.payment_status})")
            if not args.apply:
                created += 1
                continue
            sale = record_order_sale(order=order, db=db)
            if sale is not None:
                sale.created_at = order.updated_at  # date réelle de la remise
            db.commit()
            created += 1
        print(f"{created} vente(s) {'créée(s)' if args.apply else 'à créer'}, {skipped} déjà présente(s).")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
