from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass
class InventoryMetric:
    product_id: int
    product_name: str
    unit: str | None

    stock: int
    stock_value: int

    sold_7d: int
    sold_30d: int
    sold_90d: int

    velocity_30d: float
    days_of_cover: float | None
    status: str

    # Champs Stock Intelligent V1.
    # Valeurs par défaut pour conserver la compatibilité
    # avec le moteur historique merchant-wide.
    threshold: int = 0
    purchase_price: int = 0
    price: int = 0

    revenue_30d: int = 0
    cogs_30d: int = 0
    gross_margin_30d: int = 0

    rotation_proxy_30d: float | None = None

    last_sale_at: datetime | None = None
    days_since_last_sale: int | None = None

    target_stock: int = 0
    recommended_quantity: int = 0

    traffic_light: str = "green"

    # products.created_at (migration 009).
    created_at: datetime | None = None


NEW_PRODUCT_DAYS = 14


MIN_VELOCITY_DAYS = 7


def _age_days(first_seen_at: datetime | None, now: datetime) -> float:
    """Âge du produit en jours (30 si inconnu : comportement historique)."""
    if first_seen_at is None:
        return 30.0
    if first_seen_at.tzinfo is not None:
        first_seen_at = first_seen_at.replace(tzinfo=None)
    return max(0.0, (now - first_seen_at).total_seconds() / 86400)


def traffic_light(
    *,
    stock: int,
    threshold: int,
    days_of_cover: float | None,
    recommended_quantity: int,
    status: str | None = None,
) -> str:
    """Règle unique du feu, partagée par Stock intelligent et Stock 360.

    rouge  : rupture ou couverture < 2 jours ;
    orange : stock ≤ seuil, couverture < 7 jours ou commande conseillée ;
    violet : surstock (produit dormant ou lent avec du stock immobilisé) ;
    vert   : sinon.
    """
    if stock <= 0 or (days_of_cover is not None and days_of_cover < 2):
        return "red"
    if (
        stock <= threshold
        or (days_of_cover is not None and days_of_cover < 7)
        or recommended_quantity > 0
    ):
        return "orange"
    if status in ("dormant", "slow") and stock > 0:
        return "purple"
    return "green"


def _resolve_shop_id(db: Session) -> int | None:
    shop_id = (
        db.info.get("pwa_shop_id")
        or db.info.get("resolved_shop_id")
    )

    return (
        int(shop_id)
        if shop_id is not None
        else None
    )



def get_inventory_intelligence(
    *,
    merchant_id: int,
    db: Session,
    shop_id: int | None = None,
    target_cover_days: int = 30,
    safety_days: int = 7,
) -> list[InventoryMetric]:
    """
    Intelligence stock opérationnelle par boutique.

    Important :
    rotation_proxy_30d = quantité vendue sur 30 jours / stock actuel.

    Ce n'est PAS une rotation comptable basée sur le stock moyen.
    """

    resolved_shop_id = (
        int(shop_id)
        if shop_id is not None
        else _resolve_shop_id(db)
    )

    # Hors contexte boutique (bot WhatsApp sans boutique liée, conseiller) :
    # même moteur, agrégé sur toutes les boutiques du commerçant. Plus de
    # lecture de mv_stock_analytics (périmée tant qu'elle n'est pas
    # rafraîchie) : données réelles shop_inventories + products.
    all_shops = resolved_shop_id is None

    now = datetime.utcnow()  # sales.created_at est en UTC naïf

    since_7d = now - timedelta(days=7)
    since_30d = now - timedelta(days=30)
    since_90d = now - timedelta(days=90)

    rows = db.execute(
        text(
            """
            WITH sales_window AS (
                SELECT
                    si.product_id,

                    SUM(
                        CASE
                            WHEN s.created_at >= :since_7d
                            THEN si.quantity
                            ELSE 0
                        END
                    ) AS sold_7d,

                    SUM(
                        CASE
                            WHEN s.created_at >= :since_30d
                            THEN si.quantity
                            ELSE 0
                        END
                    ) AS sold_30d,

                    SUM(
                        CASE
                            WHEN s.created_at >= :since_90d
                            THEN si.quantity
                            ELSE 0
                        END
                    ) AS sold_90d,

                    SUM(
                        CASE
                            WHEN s.created_at >= :since_30d
                            THEN si.line_total
                            ELSE 0
                        END
                    ) AS revenue_30d,

                    SUM(
                        CASE
                            WHEN s.created_at >= :since_30d
                            THEN
                                si.quantity
                                * COALESCE(
                                    si.unit_cost_snapshot,
                                    0
                                )
                            ELSE 0
                        END
                    ) AS cogs_30d,

                    MAX(s.created_at) AS last_sale_at

                FROM sales s

                JOIN sale_items si
                  ON si.sale_id = s.id

                WHERE s.merchant_id = :merchant_id
                  AND (
                      :all_shops
                      OR EXISTS (
                          SELECT 1
                          FROM shop_operations so
                          WHERE so.entity_type = 'sale'
                            AND so.entity_id = s.id
                            AND so.merchant_id = s.merchant_id
                            AND so.shop_id = :shop_id
                      )
                  )
                  AND s.status <> 'cancelled'
                  AND s.created_at >= :since_90d

                GROUP BY si.product_id
            )

            , inventory AS (
                SELECT
                    si.product_id,
                    SUM(si.stock) AS stock,
                    SUM(si.threshold) AS threshold
                FROM shop_inventories si
                WHERE si.merchant_id = :merchant_id
                  AND (:all_shops OR si.shop_id = :shop_id)
                GROUP BY si.product_id
            )

            -- Lecture directe (pas de vue matérialisée) : toujours à jour
            -- après une vente, un achat ou une création de produit.
            SELECT
                p.id AS product_id,
                p.name AS product_name,
                p.unit,
                COALESCE(inv.stock, p.stock, 0) AS stock,
                COALESCE(inv.threshold, p.threshold, 0) AS threshold,
                p.purchase_price,
                p.price,
                COALESCE(inv.stock, p.stock, 0)
                    * COALESCE(p.purchase_price, 0) AS stock_value,

                COALESCE(sw.sold_7d, 0) AS sold_7d,
                COALESCE(sw.sold_30d, 0) AS sold_30d,
                COALESCE(sw.sold_90d, 0) AS sold_90d,

                COALESCE(sw.revenue_30d, 0)
                    AS revenue_30d,

                COALESCE(sw.cogs_30d, 0)
                    AS cogs_30d,

                sw.last_sale_at,

                -- products.created_at (migration 009), UTC naïf.
                p.created_at AS first_seen_at

            FROM products p

            LEFT JOIN inventory inv
              ON inv.product_id = p.id

            LEFT JOIN sales_window sw
              ON sw.product_id = p.id

            WHERE p.merchant_id = :merchant_id
              -- En boutique : seulement les produits référencés dans
              -- cette boutique. Tous boutiques : tout le catalogue.
              AND (:all_shops OR inv.product_id IS NOT NULL)

            ORDER BY
                stock_value DESC,
                p.name
            """
        ),
        {
            "merchant_id": merchant_id,
            "shop_id": resolved_shop_id or 0,
            "all_shops": all_shops,
            "since_7d": since_7d,
            "since_30d": since_30d,
            "since_90d": since_90d,
        },
    ).mappings().all()

    result: list[InventoryMetric] = []

    for row in rows:
        stock = int(row["stock"] or 0)
        threshold = int(row["threshold"] or 0)

        sold_7d = int(row["sold_7d"] or 0)
        sold_30d = int(row["sold_30d"] or 0)
        sold_90d = int(row["sold_90d"] or 0)

        revenue_30d = int(row["revenue_30d"] or 0)
        cogs_30d = int(row["cogs_30d"] or 0)

        gross_margin_30d = revenue_30d - cogs_30d

        # Un produit créé il y a 3 jours ne doit pas voir ses ventes
        # diluées sur 30 jours : on divise par ses jours d'existence
        # dans la fenêtre, bornés à [7, 30] : en dessous d'une semaine, une
        # journée de fortes ventes donnerait une commande conseillée démesurée.
        age_days = _age_days(row["first_seen_at"], now)
        velocity_days = max(MIN_VELOCITY_DAYS, min(30, ceil(age_days)))

        velocity_30d = (
            sold_30d / float(velocity_days)
            if sold_30d > 0
            else 0.0
        )

        days_of_cover = (
            stock / velocity_30d
            if velocity_30d > 0
            else None
        )

        rotation_proxy_30d = (
            sold_30d / stock
            if stock > 0
            else None
        )

        last_sale_at = row["last_sale_at"]

        days_since_last_sale = (
            max(
                0,
                (now - last_sale_at).days,
            )
            if last_sale_at is not None
            else None
        )

        target_stock = (
            ceil(
                velocity_30d
                * (
                    max(target_cover_days, 1)
                    + max(safety_days, 0)
                )
            )
            if velocity_30d > 0
            else 0
        )

        recommended_quantity = max(
            0,
            target_stock - stock,
        )

        #
        # Classification métier V1.
        #
        # Priorité :
        # 1. rupture
        # 2. besoin de réapprovisionnement
        # 3. dormant
        # 4. rotation lente
        # 5. rotation rapide
        # 6. normal
        #
        if stock <= 0:
            status = "out_of_stock"

        elif (
            velocity_30d > 0
            and (
                stock <= threshold
                or (
                    days_of_cover is not None
                    and days_of_cover < 7
                )
            )
        ):
            status = "replenish"

        elif (
            sold_90d == 0
            and last_sale_at is None
            and age_days < NEW_PRODUCT_DAYS
        ):
            status = "new"

        elif sold_90d == 0:
            status = "dormant"

        elif (
            sold_30d == 0
            or (
                days_since_last_sale is not None
                and days_since_last_sale >= 30
            )
            or (
                days_of_cover is not None
                and days_of_cover > 90
            )
        ):
            status = "slow"

        elif (
            velocity_30d > 0
            and days_of_cover is not None
            and days_of_cover <= 30
        ):
            status = "fast"

        else:
            status = "normal"

        result.append(
            InventoryMetric(
                product_id=int(row["product_id"]),
                product_name=str(row["product_name"]),
                unit=row["unit"],

                stock=stock,
                threshold=threshold,

                purchase_price=int(
                    row["purchase_price"] or 0
                ),
                price=int(row["price"] or 0),

                stock_value=int(
                    row["stock_value"] or 0
                ),

                sold_7d=sold_7d,
                sold_30d=sold_30d,
                sold_90d=sold_90d,

                revenue_30d=revenue_30d,
                cogs_30d=cogs_30d,
                gross_margin_30d=gross_margin_30d,

                velocity_30d=round(
                    velocity_30d,
                    3,
                ),

                days_of_cover=(
                    round(days_of_cover, 1)
                    if days_of_cover is not None
                    else None
                ),

                rotation_proxy_30d=(
                    round(rotation_proxy_30d, 3)
                    if rotation_proxy_30d is not None
                    else None
                ),

                last_sale_at=last_sale_at,
                days_since_last_sale=days_since_last_sale,

                target_stock=target_stock,
                recommended_quantity=recommended_quantity,

                status=status,
                created_at=row["first_seen_at"],
                traffic_light=traffic_light(
                    stock=stock,
                    threshold=threshold,
                    days_of_cover=days_of_cover,
                    recommended_quantity=recommended_quantity,
                    status=status,
                ),
            )
        )

    return result


def summarize_inventory_intelligence(
    metrics: list[InventoryMetric],
) -> dict[str, int]:
    return {
        "total_products": len(metrics),
        "out_of_stock": sum(
            item.status == "out_of_stock"
            for item in metrics
        ),
        "replenish": sum(
            item.status == "replenish"
            for item in metrics
        ),
        "fast": sum(
            item.status == "fast"
            for item in metrics
        ),
        "normal": sum(
            item.status == "normal"
            for item in metrics
        ),
        "slow": sum(
            item.status == "slow"
            for item in metrics
        ),
        "dormant": sum(
            item.status == "dormant"
            for item in metrics
        ),
        "new": sum(
            item.status == "new"
            for item in metrics
        ),
        "stock_value": sum(
            item.stock_value
            for item in metrics
        ),
        "recommended_units": sum(
            item.recommended_quantity
            for item in metrics
        ),
    }


def _money(value: int | float) -> str:
    return (
        f"{int(value):,}"
        .replace(",", " ")
        + " FCFA"
    )


def render_inventory_intelligence(
    metrics: list[InventoryMetric],
) -> str:
    if not metrics:
        return "📦 Aucun produit à analyser."

    summary = summarize_inventory_intelligence(
        metrics
    )

    lines = [
        "📦 Intelligence stock",
        "",
        (
            "Valeur totale du stock : "
            f"{_money(summary['stock_value'])}"
        ),
        (
            "À commander : "
            f"{summary['replenish']} produit(s)"
        ),
        (
            "Ruptures : "
            f"{summary['out_of_stock']}"
        ),
        (
            "Dormants : "
            f"{summary['dormant']}"
        ),
    ]

    priority = [
        item
        for item in metrics
        if item.status in {
            "out_of_stock",
            "replenish",
        }
    ]

    if priority:
        lines.extend([
            "",
            "⚠️ Priorités",
        ])

        priority.sort(
            key=lambda item: (
                item.status != "out_of_stock",
                item.days_of_cover
                if item.days_of_cover is not None
                else -1,
            )
        )

        for item in priority[:5]:
            if item.status == "out_of_stock":
                lines.append(
                    f"• {item.product_name} : rupture"
                )
            else:
                lines.append(
                    f"• {item.product_name} : "
                    f"{item.stock} "
                    f"{item.unit or 'unités'} — "
                    f"~{item.days_of_cover:.0f} jours — "
                    f"commander ~"
                    f"{item.recommended_quantity}"
                )

    dormant = [
        item
        for item in metrics
        if item.status == "dormant"
    ]

    if dormant:
        dormant.sort(
            key=lambda item: item.stock_value,
            reverse=True,
        )

        lines.extend([
            "",
            "💤 Stock dormant",
        ])

        for item in dormant[:5]:
            lines.append(
                f"• {item.product_name} : "
                f"{_money(item.stock_value)} immobilisés"
            )

    return "\n".join(lines)
