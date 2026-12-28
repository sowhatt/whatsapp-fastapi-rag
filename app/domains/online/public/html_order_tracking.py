from __future__ import annotations

from datetime import datetime, timedelta
from html import escape
from typing import Any

from app.domains.online.public.html_storefront import ASSET_VERSION, _theme_style, _whatsapp_url


def _money(value: int, currency: str) -> str:
    return f"{int(value):,}".replace(",", " ") + f" {currency}"


def _local_date(value: Any) -> str:
    """Date enregistrée en UTC, affichée à l'heure du Bénin (UTC+1, sans heure d'été)."""
    try:
        moment = datetime.fromisoformat(str(value)).replace(tzinfo=None) + timedelta(hours=1)
    except ValueError:
        return ""
    return moment.strftime("%d/%m/%Y à %H:%M")


def _next_step(store: dict[str, Any], order: dict[str, Any]) -> str:
    if order.get("status") != "cancelled":
        return str(order.get("next_step") or "")
    text = "Cette commande a été annulée : elle ne sera pas préparée."
    if order.get("payment_status") == "paid":
        return f"{text} Vous l'aviez payée : voyez le remboursement avec la boutique."
    return f"{text} Vous n'avez rien à payer. Pour en savoir plus, contactez la boutique."


def _payment(order: dict[str, Any]) -> str:
    if order.get("status") == "cancelled" and order.get("payment_status") not in {"paid", "refunded"}:
        return "Rien à payer"
    return str(order.get("payment_status_label") or order.get("payment_status"))


def render_order_tracking_page(
    *,
    store: dict[str, Any],
    order: dict[str, Any],
) -> str:
    slug = escape(str(store["slug"]), quote=True)
    title = escape(str(store.get("display_name") or "Boutique"))
    reference = escape(str(order["reference"]))
    status_label = escape(str(order.get("status_label") or order.get("status")))
    currency = str(order["currency"])
    delivery = order.get("delivery_mode") == "delivery"
    place = order.get("delivery_address") if delivery else ", ".join(
        str(x) for x in (store.get("address"), store.get("city")) if x)
    lines = "".join(
        f'<li><span>{int(i["quantity"])} × {escape(str(i["name"]))}</span><span>{_money(i["line_total"], currency)}</span></li>'
        for i in order.get("items") or [])
    items = f'<h2>Vos articles</h2><ul class="tracking-items">{lines}</ul>' if lines else ""
    fees = ""
    if delivery and order.get("status") != "cancelled":
        amount = int(order.get("delivery_amount") or 0)
        fees = f"<p>Dont livraison : {_money(amount, currency)}</p>" if amount else "<p>Frais de livraison non compris : la boutique vous les confirme.</p>"
    chat = _whatsapp_url(store, f"Bonjour, à propos de ma commande {order['reference']}.")
    contact = f'<a class="tracking-chat" href="{escape(chat, quote=True)}" target="_blank" rel="noopener">Écrire à la boutique sur WhatsApp</a>' if chat else ""

    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer">
<title>Suivi {reference} — {title}</title>
<link rel="stylesheet" href="/shop/assets/storefront.css?v={ASSET_VERSION}">
{_theme_style(store)}
</head>
<body>
<main class="tracking">
  <p class="tracking-shop">{title}</p>
  <h1>{status_label}</h1>
  <p>{escape(_next_step(store, order))}</p>
  {items}
  <p class="tracking-total"><span>Total</span><strong>{_money(int(order["total"]), currency)}</strong></p>
  {fees}
  <dl>
    <div><dt>Commande</dt><dd>{reference}</dd></div>
    <div><dt>Passée le</dt><dd>{_local_date(order.get("created_at"))}</dd></div>
    <div><dt>Paiement</dt><dd>{escape(_payment(order))}</dd></div>
    <div><dt>{"Livraison" if delivery else "Retrait"}</dt><dd>{escape(str(place or ("Adresse à confirmer" if delivery else "En boutique")))}</dd></div>
  </dl>
  <div class="tracking-actions">
    {contact}
    <button type="button" onclick="window.location.reload()">Actualiser</button>
    <a href="/shop/{slug}">Retour à la boutique</a>
  </div>
</main>
</body>
</html>"""
