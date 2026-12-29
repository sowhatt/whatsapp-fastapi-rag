"""Bot WhatsApp en lecture seule sur les données de l'application.

Le commerçant consulte (stock, prix, chiffre d'affaires, dettes) ; il
n'enregistre rien ici. Aucune fonction d'écriture n'est appelée dans ce module,
et le service du bot ouvre ses connexions en lecture seule (deploy/bot/runtime.py).

Le chiffre d'affaires vient de ``get_financial_overview``, la fonction qui
alimente l'écran Finance : les deux affichent donc le même montant.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, inspect
from sqlalchemy.orm import Session

from app.db.tenant import get_current_merchant
from app.models.customer import Customer
from app.models.product import Product
from app.models.product_detail_link import ProductDetailLink
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.rbac import is_owner_or_internal
from app.services.channel_permissions import denial_for_permission
from app.services.finance_time import zone
from app.services.financial_analysis_service import get_financial_overview
from app.services.product_detail import links_by_product, sellable_from_levels
from app.services.text_normalize import strip_accents

MAX_LINES = 30

HELP = (
    "Bonjour 👋 Je te donne les chiffres de ta boutique. Écris ou dis par exemple :\n\n"
    "📦 *Mon stock* ou *Stock du riz*\n"
    "🔴 *Stock bas*\n"
    "💰 *Chiffre d'affaires du jour* (hier, semaine, mois)\n"
    "🏷️ *Prix du riz*\n"
    "📒 *Qui me doit de l'argent ?*\n\n"
    "Pour enregistrer une vente ou changer le stock, ouvre l'application Whatzabi."
)
REFUSAL = (
    "🔒 Ici, je peux seulement consulter : je n'ai rien enregistré.\n\n"
    "Pour une vente, un achat, un paiement ou un changement de stock, "
    "ouvre l'application Whatzabi."
)


def enabled() -> bool:
    return os.getenv("WHATSAPP_READ_ONLY", "").strip().lower() in {"1", "true", "yes"}


def _plain(text: str) -> str:
    return " ".join(strip_accents(text).lower().replace("’", "'").split()).strip(" .!?")


def _money(value: int, currency: str | None) -> str:
    label = "FCFA" if currency in (None, "XOF", "XAF") else currency
    return f"{int(value):,}".replace(",", " ") + f" {label}"


# --- Compréhension -----------------------------------------------------------

_QUESTION = re.compile(
    r"^(combien|quel|quelle|quels|quelles|qui|que|est-ce|montre|affiche|donne|voir|liste|dis)\b"
)
_WRITE = re.compile(
    r"\b(j'ai (vendu|achete|paye|depense|recu|encaisse)|je (vends|vend|achete|paye)|"
    r"(m'a|m'ont|a|ont) (paye|donne|verse|rembourse)|"
    r"enregistre\w*|ajoute\w*|annule\w*|supprime\w*|efface\w*|modifie\w*|change\w*|corrige\w*|"
    r"cree\w*|mets|mettre|retire\w*|renomme\w*|nouveau produit|nouvelle vente)\b"
    r"|^(vente|vends|vendu|achat|achete|depense|paiement)\s+(?:\w+\s+){0,2}?\d"
)
_GREETING = {"bonjour", "bonsoir", "salut", "hello", "bjr", "bsr", "menu", "aide", "help", "merci"}
_DEBT = re.compile(r"\b(dettes?|creances?|credits?|qui (me|nous) doi\w+|on me doit|me doivent)\b")
_REVENUE = re.compile(
    r"\b(chiffres?( d'?\s?affaires?)?|ca|bilan|resume|recettes?|ventes?|vendu|marge|benefices?|total du jour)\b"
)
_LOW = re.compile(r"\b(stock bas|rupture|manque\w*|bientot fini|reapprovision\w*|recommander)\b")
_PRICE = re.compile(r"\b(?:prix|combien coute(?:nt)?)\b(.*)")
_STOCK = re.compile(r"\b(stocks?|inventaire|reste\w*)\b")
_FILLER = {
    "stock", "stocks", "inventaire", "reste", "restent", "rest", "mon", "mes", "ma", "le", "la", "les",
    "l", "de", "du", "des", "d", "en", "il", "me", "m", "nous", "combien", "quel", "quelle", "quels",
    "quelles", "est", "sont", "montre", "moi", "affiche", "voir", "donne", "ai", "j", "je", "y", "a",
    "t", "dans", "actuel", "actuelle", "produits", "produit", "tout", "tous", "svp", "stp", "plait",
    "s", "te", "boutique", "magasin", "liste", "encore", "que", "qu", "vente", "achat", "sacs", "sac",
    "aujourd", "hui", "maintenant", "dis", "etat", "un", "une", "au",
}


def _product_words(text: str, extra: set[str] = frozenset()) -> list[str]:
    words = re.findall(r"[a-z0-9]+", _plain(text))
    return [w for w in words if w not in _FILLER and w not in extra]


def _period(text: str, today: date) -> tuple[date, date, str] | None:
    """Période demandée. None si la date écrite n'existe pas."""
    match = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?\b", text)
    if match:
        day, month, year = match.groups()
        try:
            wanted = date(int(year) + (2000 if len(year) == 2 else 0) if year else today.year, int(month), int(day))
            if not year and wanted > today:
                wanted = wanted.replace(year=today.year - 1)
        except ValueError:
            return None
        return wanted, wanted, f"du {wanted:%d/%m/%Y}"
    if re.search(r"avant[- ]hier", text):
        day = today - timedelta(days=2)
        return day, day, "d'avant-hier"
    if re.search(r"\bhier\b", text):
        day = today - timedelta(days=1)
        return day, day, "d'hier"
    past = re.search(r"\b(dernier|derniere|passe|passee|precedente?)\b", text)
    if "semaine" in text:
        start = today - timedelta(days=today.weekday())
        if past:
            return start - timedelta(days=7), start - timedelta(days=1), "de la semaine dernière"
        return start, today, "de la semaine"
    if re.search(r"\bmois\b", text):
        start = today.replace(day=1)
        if past:
            end = start - timedelta(days=1)
            return end.replace(day=1), end, "du mois dernier"
        return start, today, "du mois"
    if re.search(r"\b(annee|an)\b", text):
        if past:
            return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), "de l'année dernière"
        return today.replace(month=1, day=1), today, "de l'année"
    return today, today, "du jour"


# --- Boutique ----------------------------------------------------------------

def _choose_shop(text: str, db: Session) -> tuple[Shop | None, str | None]:
    """Boutique visée, ou un message. Seul le propriétaire peut en nommer une autre."""
    shops = (
        db.query(Shop)
        .filter(Shop.merchant_id == get_current_merchant(db), Shop.is_active.is_(True))
        .order_by(Shop.id)
        .all()
    )
    current_id = db.info.get("pwa_shop_id") or db.info.get("resolved_shop_id")
    if is_owner_or_internal(db):
        plain = f" {_plain(text)} "
        named = [s for s in shops if len(_plain(s.name)) > 2 and f" {_plain(s.name)} " in plain]
        if named:
            return max(named, key=lambda s: len(s.name)), None
    for shop in shops:
        if shop.id == current_id:
            return shop, None
    if current_id is None and is_owner_or_internal(db):
        if len(shops) == 1:
            return shops[0], None
        if shops:
            names = "\n".join(f"• {s.name}" for s in shops)
            return None, f"Tu as plusieurs boutiques. Ajoute le nom dans ta question :\n{names}"
    return None, "Je ne trouve pas de boutique active pour ton numéro. Ouvre l'application Whatzabi."


# --- Réponses ----------------------------------------------------------------

def _levels(shop: Shop, db: Session):
    rows = (
        db.query(Product.id, Product.name, Product.unit, Product.price,
                 func.coalesce(ShopInventory.stock, 0), func.coalesce(ShopInventory.threshold, 0))
        .join(ShopInventory, (ShopInventory.product_id == Product.id) & (ShopInventory.shop_id == shop.id))
        .filter(Product.merchant_id == shop.merchant_id)
        .order_by(func.lower(Product.name))
        .all()
    )
    # La table du détail (sac/kilo) n'arrive qu'avec la migration 020.
    links = (
        links_by_product(db, shop.merchant_id)
        if inspect(db.connection()).has_table(ProductDetailLink.__tablename__) else {}
    )
    return rows, {row[0]: int(row[4]) for row in rows}, links


def _match(rows, words: list[str]):
    def forms(word):
        return {word, word.rstrip("s"), word.rstrip("x")}

    found = []
    for row in rows:
        name = [f for w in re.findall(r"[a-z0-9]+", _plain(row[1])) for f in forms(w)]
        if all(forms(word) & set(name) for word in words):
            found.append(row)
    return found


def _stock_line(row, levels, links) -> str:
    product_id, name, unit, _price, stock, threshold = row
    mark = " 🔴" if threshold and stock <= threshold else ""
    line = f"• {name} : *{stock}* {unit or ''}".rstrip() + mark
    sellable = sellable_from_levels(product_id, levels, links)
    if sellable != stock:
        line += f" ({sellable} en ouvrant le gros)"
    return line


def _stock(text: str, shop: Shop, db: Session, low: bool) -> str:
    rows, levels, links = _levels(shop, db)
    if not rows:
        return f"📦 {shop.name} : aucun produit en stock pour l'instant."
    if low:
        rows = [r for r in rows if (r[5] and r[4] <= r[5]) or sellable_from_levels(r[0], levels, links) <= 0]
        if not rows:
            return f"🟢 {shop.name} : aucun produit en rupture ou sous son seuil d'alerte."
        title = f"🔴 Stock bas, {shop.name}"
    else:
        words = _product_words(text, set(re.findall(r"[a-z0-9]+", _plain(shop.name))))
        title = f"📦 Stock, {shop.name}"
        if words:
            rows = _match(rows, words)
            if not rows:
                return f"Je ne trouve pas « {' '.join(words)} » dans {shop.name}. Écris *Mon stock* pour la liste."
    lines = [title, ""] + [_stock_line(r, levels, links) for r in rows[:MAX_LINES]]
    if len(rows) > MAX_LINES:
        lines += ["", f"… et {len(rows) - MAX_LINES} autres. Demande un produit précis, par exemple *Stock du riz*."]
    return "\n".join(lines)


def _prices(words: list[str], shop: Shop, db: Session) -> str:
    if not words:
        return "De quel produit ? Écris par exemple *Prix du riz*."
    rows = _match(_levels(shop, db)[0], words)
    if not rows:
        return f"Je ne trouve pas « {' '.join(words)} » dans {shop.name}."
    return "\n".join(
        [f"🏷️ Prix de vente, {shop.name}", ""]
        + [f"• {r[1]} : *{_money(r[3] or 0, shop.currency_code)}*" + (f" / {r[2]}" if r[2] else "")
           for r in rows[:MAX_LINES]]
    )


def _revenue(text: str, shop: Shop, db: Session) -> str:
    today = datetime.now(zone(db, shop.id)).date()
    period = _period(text, today)
    if period is None:
        return "Je n'ai pas compris la date. Écris par exemple *Ventes du 24/12*."
    since, until, label = period
    data = get_financial_overview(
        merchant_id=shop.merchant_id, shop_id=shop.id, db=db, since=since, until=until
    )
    if data.other_currency_count:
        return "Cette boutique a des opérations en plusieurs devises. Ouvre l'écran Finance de l'application."
    money = lambda value: _money(value, shop.currency_code)  # noqa: E731
    lines = [
        f"💰 Chiffre d'affaires {label}, {shop.name}", "",
        f"*{money(data.sales_total)}* ({data.sales_count} vente{'s' if data.sales_count > 1 else ''})",
        f"Encaissé : {money(data.sales_paid)}",
    ]
    if data.customer_credit_generated:
        lines.append(f"Reste à payer sur ces ventes : {money(data.customer_credit_generated)}")
    if data.expenses_total:
        lines.append(f"Dépenses : {money(data.expenses_total)}")
    if data.sales_count:
        lines.append(
            "Marge : non calculable, il manque des prix d'achat" if data.unknown_cost_lines
            else f"Marge : {money(data.gross_margin)}"
        )
    return "\n".join(lines)


def _debts(shop: Shop, db: Session) -> str:
    total = func.sum(Sale.remaining_amount)
    rows = (
        db.query(Customer.name, total)
        .join(Sale, Sale.customer_id == Customer.id)
        .join(ShopOperation, (ShopOperation.entity_type == "sale") & (ShopOperation.entity_id == Sale.id))
        .filter(ShopOperation.shop_id == shop.id, Sale.status != "cancelled", Sale.remaining_amount > 0)
        .group_by(Customer.id, Customer.name)
        .order_by(total.desc())
        .all()
    )
    if not rows:
        return f"📒 {shop.name} : personne ne te doit d'argent."
    lines = [f"📒 On te doit *{_money(sum(int(r[1]) for r in rows), shop.currency_code)}*, {shop.name}", ""]
    lines += [f"• {name} : {_money(amount, shop.currency_code)}" for name, amount in rows[:MAX_LINES]]
    if len(rows) > MAX_LINES:
        lines.append(f"… et {len(rows) - MAX_LINES} autres clients.")
    return "\n".join(lines)


def _answer(text: str, db: Session) -> str:
    plain = _plain(text)
    if plain in _GREETING:
        return HELP
    question = bool(_QUESTION.match(plain)) or (text or "").strip().endswith("?")
    if not question and _WRITE.search(plain):
        return REFUSAL

    price = _PRICE.search(plain)
    if price:
        need, what, kind = "product.read", "de consulter les produits", "price"
    elif _DEBT.search(plain):
        need, what, kind = "report.read", "de consulter les dettes", "debt"
    elif _LOW.search(plain):
        need, what, kind = "stock.read", "de consulter le stock", "low"
    elif _STOCK.search(plain):
        need, what, kind = "stock.read", "de consulter le stock", "stock"
    elif _REVENUE.search(plain):
        need, what, kind = "report.read", "de consulter ces chiffres", "revenue"
    else:
        return HELP

    denial = denial_for_permission(db, need, what)
    if denial is not None:
        return denial
    shop, message = _choose_shop(text, db)
    if shop is None:
        return message
    if kind == "price":
        return _prices(_product_words(price.group(1), set(re.findall(r"[a-z0-9]+", _plain(shop.name)))), shop, db)
    if kind == "debt":
        return _debts(shop, db)
    if kind == "revenue":
        return _revenue(plain, shop, db)
    return _stock(text, shop, db, low=kind == "low")


def process_read_only_message(*, message_type: str, text: str | None, db: Session, **_ignored) -> dict:
    """Même contrat de retour que ``process_incoming_message``, sans action possible."""
    if message_type not in {"text", "audio"} or not (text or "").strip():
        return {"status": "ignored", "reply_text": None, "action": None}
    try:
        reply = _answer(text, db)
    except HTTPException as exc:
        reply = f"❌ {exc.detail}"
    except Exception as exc:  # noqa: BLE001 - le détail reste dans les journaux
        print("READ-ONLY BOT ERROR:", type(exc).__name__, str(exc)[:300])
        reply = "❌ Je n'arrive pas à lire tes chiffres pour le moment. Réessaie dans un instant."
    finally:
        db.rollback()
    return {"status": "reply", "reply_text": reply, "action": None}
