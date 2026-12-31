"""Clôture de journée : résumé d'une session de caisse fermée, prêt à envoyer sur WhatsApp.

L'envoi est manuel (lien wa.me), comme les relances de créances : aucun modèle de message
Meta n'est nécessaire et le commerçant garde la main sur ce qu'il partage.
"""
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.service_desk import NOT_SERVICE_SQL
from app.models.cash_session import CashSession
from app.models.merchant import Merchant
from app.models.shop import Shop
from app.services.debt_reminder import fr_date, money, whatsapp_number, whatsapp_url

CHANNEL_LABEL = {"cash": "Espèces", "mobile_money": "Mobile Money", "card": "Carte", "bank_transfer": "Virement"}


def _window(session: CashSession) -> dict:
    return {"since": session.opened_at, "until": session.closed_at or datetime.now(timezone.utc)}


def build_closing(db: Session, session: CashSession) -> dict:
    shop = db.query(Shop).filter(Shop.id == session.shop_id).first()
    merchant = db.query(Merchant).filter(Merchant.id == session.merchant_id).first()
    currency = shop.currency_code if shop else None
    params = {"shop": session.shop_id, "merchant": session.merchant_id, **_window(session)}

    sales_count, sales_total = db.execute(text("""
        SELECT COUNT(*), COALESCE(SUM(s.total_amount), 0) FROM sales s
        JOIN shop_operations o ON o.entity_type = 'sale' AND o.entity_id = s.id
        WHERE o.shop_id = :shop AND s.status <> 'cancelled'
          AND (s.created_at AT TIME ZONE 'UTC') >= :since AND (s.created_at AT TIME ZONE 'UTC') < :until"""), params).one()

    by_channel = {
        row[0]: int(row[1])
        for row in db.execute(text("""
            SELECT p.channel, COALESCE(SUM(p.amount), 0) FROM payments p
            JOIN shop_operations o ON o.entity_type = 'sale' AND o.entity_id = p.sale_id
            WHERE o.shop_id = :shop
              AND (p.paid_at AT TIME ZONE 'UTC') >= :since AND (p.paid_at AT TIME ZONE 'UTC') < :until
            GROUP BY p.channel ORDER BY 2 DESC"""), params)
        if int(row[1]) > 0
    }

    recv_count, recv_total, late_count = db.execute(text("""
        SELECT COUNT(*), COALESCE(SUM(s.remaining_amount), 0),
               COUNT(*) FILTER (WHERE s.due_date IS NOT NULL AND s.due_date < CURRENT_DATE)
        FROM sales s JOIN shop_operations o ON o.entity_type = 'sale' AND o.entity_id = s.id
        WHERE o.shop_id = :shop AND s.status <> 'cancelled' AND s.remaining_amount > 0"""), params).one()

    out_names = [r[0] for r in db.execute(text(
        "SELECT name FROM products WHERE merchant_id = :merchant AND stock <= 0" + NOT_SERVICE_SQL + " ORDER BY name LIMIT 50"), params)]

    closed_day = (session.closed_at or datetime.now(timezone.utc)).date()
    lines = [f"🧾 Clôture de caisse — {(shop.name if shop else None) or (merchant.shop_name if merchant else None) or 'Boutique'}",
             fr_date(closed_day), ""]
    lines.append(f"Ventes : {int(sales_count)} pour {money(int(sales_total), currency)}")
    if by_channel:
        lines.append("Encaissé : " + " · ".join(f"{CHANNEL_LABEL.get(k, k)} {money(v, currency)}" for k, v in by_channel.items()))
    lines += ["", "Caisse (espèces)",
              f"Fond de départ : {money(session.opening_float, currency)}",
              f"Attendu : {money(session.expected_cash, currency)}",
              f"Compté : {money(session.counted_cash, currency)}"]
    variance = int(session.variance or 0)
    if variance == 0:
        lines.append("Caisse juste ✓")
    else:
        sign = "+" if variance > 0 else "−"
        lines.append(f"Écart : {sign}{money(abs(variance), currency)}" + (f" ({session.variance_reason})" if session.variance_reason else ""))
    if int(recv_count):
        late = f", dont {int(late_count)} en retard" if int(late_count) else ""
        lines += ["", f"À recevoir : {money(int(recv_total), currency)} ({int(recv_count)} vente{'s' if int(recv_count) > 1 else ''}{late})"]
    if out_names:
        shown = ", ".join(out_names[:3]) + ("…" if len(out_names) > 3 else "")
        lines += ["", f"Ruptures : {len(out_names)} ({shown})"]
    message = "\n".join(lines)

    def one_line(value: str) -> str:
        return " ".join(str(value).replace("\u202f", " ").replace("\u00a0", " ").split())

    if variance == 0:
        variance_text = "caisse juste"
    else:
        variance_text = f"{'+' if variance > 0 else '-'}{money(abs(variance), currency)}" + (f" ({session.variance_reason})" if session.variance_reason else "")
    template_params = [one_line(p) for p in (
        (shop.name if shop else None) or (merchant.shop_name if merchant else None) or "Boutique",
        fr_date(closed_day),
        f"{int(sales_count)} pour {money(int(sales_total), currency)}",
        money(session.expected_cash, currency),
        money(session.counted_cash, currency),
        variance_text,
        f"{money(int(recv_total), currency)} ({int(recv_count)} vente{'s' if int(recv_count) > 1 else ''})" if int(recv_count) else "rien",
        f"{len(out_names)} produit{'s' if len(out_names) > 1 else ''} en rupture" if out_names else "aucune",
    )]

    number = whatsapp_number(merchant.whatsapp_number, merchant.country_code) if merchant else None
    return {
        "message": message,
        "whatsapp_url": whatsapp_url(number, message),
        "recipient": number,
        "template_params": template_params,
        "summary": {
            "sales_count": int(sales_count), "sales_total": int(sales_total), "by_channel": by_channel,
            "receivables_total": int(recv_total), "receivables_count": int(recv_count), "out_of_stock": len(out_names),
        },
    }
