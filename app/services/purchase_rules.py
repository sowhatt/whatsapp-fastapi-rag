"""Règles métier des achats : cohérence des montants, échéance, devise et CMUP.

Toutes les fonctions lèvent HTTPException(400) en cas d'incohérence : un achat
incohérent n'est jamais « réparé » silencieusement.
"""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

from app.models.shop import Shop
from app.services.operation_currency import operation_currency
from app.services.shop_context_service import get_current_shop_id

# Écart relatif toléré entre original_amount × exchange_rate et le total
# (taux affichés arrondis à quelques décimales, arrondis ligne par ligne).
CURRENCY_RELATIVE_TOLERANCE = Decimal("0.005")


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def check_line_total(quantity: int, unit_cost: int, line_total: int) -> None:
    """line_total fourni doit valoir unit_cost × quantity, à l'arrondi du coût
    unitaire près (unit_cost peut être l'arrondi de line_total / quantity :
    l'écart maximal est alors quantity / 2)."""
    expected = unit_cost * quantity
    if 2 * abs(line_total - expected) > quantity:
        raise HTTPException(
            status_code=400,
            detail=(
                "Total de ligne incohérent : "
                f"{quantity} × {unit_cost} = {expected}, pas {line_total}"
            ),
        )


def shop_today(db):
    """Date du jour dans le fuseau métier de la boutique (UTC à défaut)."""
    tz = timezone.utc
    shop_id = get_current_shop_id(db)
    if shop_id is not None:
        name = db.query(Shop.business_timezone).filter(Shop.id == shop_id).scalar()
        if name:
            try:
                tz = ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError):
                tz = timezone.utc
    return datetime.now(tz).date()


def check_due_date(db, due_date) -> None:
    if due_date is not None and due_date < shop_today(db):
        raise HTTPException(
            status_code=400,
            detail="La date d'échéance ne peut pas être dans le passé",
        )


def check_currency(db, payload, total_amount: int) -> None:
    """Vérifie original_amount × exchange_rate ≈ total (devise de la boutique)."""
    rate = payload.exchange_rate
    shop_currency = (operation_currency(db) or "XOF").upper()
    original_currency = (payload.original_currency or "XOF").upper()

    if rate is None:
        if original_currency != shop_currency and payload.original_amount is not None:
            raise HTTPException(
                status_code=400,
                detail="Taux de change obligatoire pour un achat en devise étrangère",
            )
        return

    rate = Decimal(str(rate))
    if rate <= 0:
        raise HTTPException(
            status_code=400,
            detail="Le taux de change doit être strictement positif",
        )
    if payload.original_amount is None:
        return
    if payload.original_amount < 0:
        raise HTTPException(400, "Le montant d'origine ne peut pas être négatif")

    converted = Decimal(payload.original_amount) * rate
    tolerance = max(Decimal(1), Decimal(total_amount) * CURRENCY_RELATIVE_TOLERANCE)
    if abs(converted - Decimal(total_amount)) > tolerance:
        raise HTTPException(
            status_code=400,
            detail=(
                "Conversion incohérente : "
                f"{payload.original_amount} {original_currency} × {rate} "
                f"≈ {_round_half_up(converted)}, pas {total_amount}"
            ),
        )


def weighted_average_cost(
    stock_before: int,
    current_cost: int | None,
    quantity: int,
    line_total: int,
) -> int:
    """Coût moyen unitaire pondéré après une entrée en stock.

    (stock_avant × coût_actuel + coût de la ligne) / (stock_avant + quantité),
    arrondi à l'entier. Si le stock d'avant est ≤ 0 (rupture, stock négatif
    hérité), l'ancien coût ne pèse plus : on prend le coût de l'achat.
    """
    if quantity <= 0:
        return int(current_cost or 0)
    if stock_before <= 0:
        return _round_half_up(Decimal(line_total) / quantity)
    numerator = Decimal(stock_before) * int(current_cost or 0) + line_total
    return _round_half_up(numerator / (stock_before + quantity))


def reverse_weighted_average_cost(
    stock_before_removal: int,
    current_cost: int | None,
    quantity: int,
    line_total: int,
) -> int:
    """Recalcul inverse à l'annulation d'un achat.

    Choix : on retire la valeur de l'achat annulé de la valeur du stock
    actuel, (stock × coût_actuel − coût de la ligne) / (stock − quantité).
    C'est exact si rien n'a bougé depuis l'achat ; sinon c'est une
    approximation. On conserve le coût actuel quand le stock restant est nul
    ou quand le résultat n'est pas strictement positif (ventes intercalées :
    on ne peut plus isoler la valeur, mieux vaut garder le dernier coût connu).
    """
    current = int(current_cost or 0)
    remaining = stock_before_removal - quantity
    if remaining <= 0:
        return current
    numerator = Decimal(stock_before_removal) * current - line_total
    if numerator <= 0:
        return current
    return _round_half_up(numerator / remaining)


def check_purchase_date(db, moment) -> None:
    """R6 : date d'achat déclarée. Même règle que les ventes (check_declared_moment) :
    jusqu'à 72 h dans le passé pour tous ; au-delà, permission purchase.backdate
    ou sale.backdate (propriétaire, gérant) ; jamais plus de 5 min dans le futur,
    même avec permission."""
    from app.rbac import current_has_permission
    from app.services.payment_dates import MAX_FUTURE, check_declared_moment
    if moment is None:
        return
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if moment > datetime.now(timezone.utc) + MAX_FUTURE:
        raise HTTPException(400, "La date d'achat ne peut pas être dans le futur (tolérance 5 minutes)")
    if current_has_permission(db, "purchase.backdate"):
        return
    check_declared_moment(db, moment, "La date d'achat")
