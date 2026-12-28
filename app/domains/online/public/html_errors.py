"""Pages d'erreur des boutiques : une phrase claire et un chemin de retour, jamais de texte technique."""
from __future__ import annotations

import re
from html import escape

from app.domains.online.public.html_storefront import ASSET_VERSION

_SHOP = re.compile(r"^/shop/([a-z0-9-]{1,80})(?:/(p|rayon|order)/[^/]+)?/?$", re.I)


def is_shop_page(path: str) -> bool:
    return path.startswith("/shop/") and not path.startswith(("/shop/assets/", "/shop/media/"))


def render_shop_error(*, path: str, status: int, detail: str | None) -> str:
    match = _SHOP.match(path)
    slug, kind = (match[1], match[2]) if match else ("", None)
    shop_open = kind is not None and detail != "Boutique introuvable"
    form = ""
    if kind == "order" and shop_open:
        title = "Retrouver votre commande"
        text = "Écrivez le numéro de téléphone donné au moment de la commande."
        if status == 404:
            title, text = "Commande introuvable", "Ce numéro de téléphone ne correspond pas à cette commande. Vérifiez-le puis réessayez."
        form = (f'<form method="get" action="{escape(path, quote=True)}"><label for="phone">Votre téléphone</label>'
                '<input id="phone" name="phone" type="tel" autocomplete="tel" minlength="3" maxlength="40" required>'
                '<button class="primary-action" type="submit">Voir ma commande</button></form>')
    elif status == 409:
        title, text = "Boutique indisponible", "Cette boutique ne prend pas de commande en ligne pour le moment."
        shop_open = False
    elif status >= 500:
        title, text = "Un problème est survenu", "Réessayez dans un instant."
    elif kind == "p" and shop_open:
        title, text = "Produit introuvable", "Ce produit n'est plus en vente ou l'adresse est incomplète."
    elif kind == "rayon" and shop_open:
        title, text = "Rayon introuvable", "Ce rayon n'existe plus dans cette boutique."
    else:
        title, text = "Boutique introuvable", "Cette boutique n'est pas en ligne ou l'adresse est incomplète. Vérifiez le lien reçu du commerçant."
    back = f'<a class="page-back" href="/shop/{escape(slug, quote=True)}">Voir la boutique</a>' if shop_open else ""
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>{escape(title)}</title>
<link rel="stylesheet" href="/shop/assets/storefront.css?v={ASSET_VERSION}"></head>
<body><main class="page-message"><h1>{escape(title)}</h1><p>{escape(text)}</p>{form}{back}</main>
<footer class="store-footer">Boutique propulsée par <strong>Whatzabi</strong></footer></body></html>"""
