"""Bilan quotidien par push : chaque jour à 19h, heure locale de la boutique, même sans vente."""
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services.service_desk import NOT_SERVICE_SQL
from app.models.push_daily_digest import PushDailyDigest
from app.models.push_subscription import PushSubscription
from app.models.shop import Shop
from app.services import push as push_service
from app.services.debt_reminder import fr_date, money

log = logging.getLogger("whatzabi.push.digest")
DIGEST_HOUR = 19
GRACE_HOURS = 3  # rattrapage après un redémarrage : on envoie encore jusqu'à 22h
DEFAULT_TZ = "Africa/Porto-Novo"


# Un kilo à zéro n'est pas une rupture : c'est le sac dont il sort qui compte.
_NOT_DETAIL = " AND NOT EXISTS (SELECT 1 FROM product_detail_links l WHERE l.product_id = products.id)" + NOT_SERVICE_SQL


def shop_tz(shop: Shop) -> ZoneInfo:
    try:
        return ZoneInfo(shop.business_timezone or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def day_bounds_utc(local_day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime(local_day.year, local_day.month, local_day.day, tzinfo=tz)
    end = start + timedelta(days=1)
    to_utc = lambda d: d.astimezone(timezone.utc).replace(tzinfo=None)  # noqa: E731
    return to_utc(start), to_utc(end)


def build_digest(db: Session, shop: Shop, local_day: date) -> dict:
    tz = shop_tz(shop)
    since, until = day_bounds_utc(local_day, tz)
    params = {"shop": shop.id, "merchant": shop.merchant_id, "since": since, "until": until}

    sales_count, sales_total = db.execute(text("""
        SELECT COUNT(*), COALESCE(SUM(s.total_amount), 0) FROM sales s
        JOIN shop_operations o ON o.entity_type = 'sale' AND o.entity_id = s.id
        WHERE o.shop_id = :shop AND s.status <> 'cancelled'
          AND s.created_at >= :since AND s.created_at < :until"""), params).one()

    expenses = db.execute(text("""
        SELECT COALESCE(SUM(f.amount), 0) FROM financial_entries f
        JOIN shop_operations o ON o.entity_type = 'financial_entry' AND o.entity_id = f.id
        WHERE o.shop_id = :shop AND f.entry_type = 'expense'
          AND f.created_at >= :since AND f.created_at < :until"""), params).scalar()

    moved_out, moved_in, moved_products = db.execute(text("""
        SELECT COALESCE(SUM(CASE WHEN quantity < 0 THEN -quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN quantity > 0 THEN quantity ELSE 0 END), 0),
               COUNT(DISTINCT product_id)
        FROM stock_movements
        WHERE merchant_id = :merchant AND created_at >= :since AND created_at < :until"""), params).one()

    out_count = int(db.execute(text(
        "SELECT COUNT(*) FROM products WHERE merchant_id = :merchant AND stock <= 0" + _NOT_DETAIL), params).scalar() or 0)
    out_names = [r[0] for r in db.execute(text(
        "SELECT name FROM products WHERE merchant_id = :merchant AND stock <= 0" + _NOT_DETAIL + " ORDER BY name LIMIT 3"), params)]

    cur = shop.currency_code
    shop_label = shop.name or "Boutique"
    if int(moved_products):
        moved_full = f"{int(moved_out)} sorti(s), {int(moved_in)} entré(s) ({int(moved_products)} produit(s))"
        moved_short = f"{int(moved_out)} sortie(s)"
    else:
        moved_full = moved_short = "aucun"
    if out_count:
        shown = ", ".join(out_names) + ("…" if out_count > 3 else "")
        out_full = f"{out_count} ({shown})"
    else:
        out_full = "aucune"
    lines = [
        ("Chiffre d'affaires", money(int(sales_total), cur)),
        ("Nombre de ventes", str(int(sales_count))),
        ("Dépenses", money(int(expenses), cur)),
        ("Stock en mouvement", moved_full),
        ("Ruptures", out_full),
    ]
    # Texte de la notification : 2 lignes courtes (les téléphones tronquent le reste).
    body = (f"CA {money(int(sales_total), cur)} · {int(sales_count)} vente(s) · Dép. {money(int(expenses), cur)}\n"
            f"Stock : {moved_short} · Ruptures : {out_count}")
    return {
        "title": f"Bilan du jour — {shop_label}",
        "body": body,
        "url": "/auth/app?open=digest",
        "view": "digest",
        "tag": f"digest-{shop.id}-{local_day.isoformat()}",
        "lines": [{"label": k, "value": v} for k, v in lines],
        "date": fr_date(local_day),
        "summary": {"sales_count": int(sales_count), "sales_total": int(sales_total), "expenses": int(expenses),
                    "moved_out": int(moved_out), "moved_in": int(moved_in), "out_of_stock": out_count,
                    "date": fr_date(local_day)},
    }


def due_local_day(shop: Shop, now_utc: datetime) -> date | None:
    """Jour local à bilanter si l'heure locale est dans la fenêtre 19h–22h, sinon None."""
    local = now_utc.astimezone(shop_tz(shop))
    if DIGEST_HOUR <= local.hour < DIGEST_HOUR + GRACE_HOURS:
        return local.date()
    return None


def _claim(db: Session, shop: Shop, local_day: date) -> PushDailyDigest | None:
    row = PushDailyDigest(merchant_id=shop.merchant_id, shop_id=shop.id, digest_date=local_day,
                          sent_count=0, created_at=datetime.utcnow())
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return row


def run_once(db: Session, now_utc: datetime | None = None) -> int:
    """Envoie les bilans dus. Retourne le nombre de boutiques traitées. Idempotent."""
    if not push_service.enabled():
        return 0
    now_utc = now_utc or datetime.now(timezone.utc)
    merchants = [r[0] for r in db.query(PushSubscription.merchant_id)
                 .filter(PushSubscription.role.in_(("OWNER", "MANAGER"))).distinct().all()]
    done = 0
    for merchant_id in merchants:
        for shop in db.query(Shop).filter(Shop.merchant_id == merchant_id, Shop.is_active.is_(True)).all():
            local_day = due_local_day(shop, now_utc)
            if local_day is None:
                continue
            row = _claim(db, shop, local_day)
            if row is None:
                continue
            try:
                payload = build_digest(db, shop, local_day)
                for key in ("summary", "lines", "date"):
                    payload.pop(key, None)
                row.sent_count = push_service.notify_deciders(db, merchant_id, payload)
                db.commit()
                done += 1
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("bilan du jour shop=%s", shop.id)
    return done


def _loop(interval: int) -> None:
    from app.db.session import SessionLocal

    while True:
        db = SessionLocal()
        try:
            run_once(db)
        except Exception:  # noqa: BLE001
            log.exception("planificateur bilan")
        finally:
            db.close()
        time.sleep(interval)


def start_scheduler(interval: int = 60) -> bool:
    """Lance le planificateur (thread daemon). Désactivable avec WHATZABI_DIGEST_SCHEDULER=0."""
    if os.getenv("WHATZABI_DIGEST_SCHEDULER", "1") == "0" or not push_service.enabled():
        return False
    threading.Thread(target=_loop, args=(interval,), daemon=True, name="push-digest").start()
    return True
