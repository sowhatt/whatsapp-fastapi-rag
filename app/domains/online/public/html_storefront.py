from __future__ import annotations

import json
from html import escape
from typing import Any
from urllib.parse import quote

from app.domains.online.public.html_service import SERVICE_HEAD, SERVICE_SCRIPT, card_action, service_block, shown_price
from app.domains.online.foundation.theme import is_light as _is_light, safe_color as _color, store_theme

# Change à chaque évolution du CSS/JS de la vitrine : contourne le cache navigateur (1 h).
ASSET_VERSION = "20261231a"


def _theme_style(store: dict[str, Any]) -> str:
    """Couleurs de la boutique, validées (jamais de CSS libre venant de la base)."""
    theme = store_theme(store.get("primary_color"))
    accent = _color(store.get("accent_color"), "#1a7f37")
    return (f"<style>:root{{--brand:{theme['brand']};--accent:{accent};--on-brand:{theme['on_brand']};"
            f"--deep:{theme['deep']};--tint:{theme['tint']}}}</style>") + _favicon(store)


def _money(value: int | None, currency: str) -> str:
    if value is None:
        return "Prix sur demande"
    return f"{int(value):,}".replace(",", " ") + f" {currency}"


_AVAILABILITY = {
    "in_stock": ("En stock", "ok"),
    "low_stock": ("Dernières unités", "low"),
    "out_of_stock": ("Épuisé", "out"),
}


def _availability_state(product: dict[str, Any]) -> str:
    state = product.get("availability")
    if state in _AVAILABILITY:
        return state
    return "in_stock" if product.get("available") else "out_of_stock"


def _badge(product: dict[str, Any]) -> str:
    label, tone = _AVAILABILITY[_availability_state(product)]
    return f'<span class="badge badge-{tone}">{label}</span>'


def _whatsapp_url(store: dict[str, Any], message: str) -> str | None:
    """Lien wa.me vers le numéro publié par le commerçant ; None s'il n'en a pas publié."""
    digits = "".join(ch for ch in str(store.get("contact_whatsapp") or "") if ch.isdigit())
    if not 8 <= len(digits) <= 15:
        return None
    return f"https://wa.me/{digits}?text={quote(message, safe='')}"


def _favicon(store: dict[str, Any]) -> str:
    """Icône d'onglet : initiale de la boutique sur sa couleur (évite aussi le 404 /favicon.ico)."""
    brand = _color(store.get("primary_color"), "#171717")
    initial = escape(str(store.get("display_name") or "").strip()[:1].upper() or "W")
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='{brand}'/>"
           f"<text x='32' y='44' font-size='34' font-family='sans-serif' font-weight='700' text-anchor='middle' fill='#fff'>{initial}</text></svg>")
    return f'<link rel="icon" href="data:image/svg+xml,{quote(svg, safe="")}">'


def _info_band(store: dict[str, Any]) -> str:
    """Infos pratiques en tête de vitrine : retrait, livraison, paiement, adresse."""
    capabilities = set(store.get("capabilities") or [])
    items = []
    if "pickup" in capabilities:
        items.append("Retrait en boutique")
    if "delivery" in capabilities:
        items.append("Livraison")
    items.append("Paiement à la livraison ou au retrait")
    items.append("Mobile Money (à confirmer avec le commerçant)")
    where = ", ".join(x for x in (store.get("address"), store.get("city")) if x)
    if where:
        items.append(where)
    pills = "".join(f"<li>{escape(str(item))}</li>" for item in items)
    chat = _whatsapp_url(store, f"Bonjour {store.get('display_name') or ''}, j'ai une question sur votre boutique.")
    if chat:
        pills += f'<li class="info-chat"><a href="{escape(chat, quote=True)}" rel="noopener" target="_blank">💬 Nous écrire sur WhatsApp</a></li>'
    return f'<ul class="info-band" aria-label="Informations pratiques">{pills}</ul>'


def _rayons(products: list[dict[str, Any]]) -> str:
    names: list[str] = []
    for product in products:
        name = product.get("category")
        if name and name not in names:
            names.append(str(name))
    if len(names) < 2:
        return ""
    chips = '<button type="button" class="rayon active" data-category="">Tous</button>' + "".join(
        f'<button type="button" class="rayon" data-category="{escape(n, quote=True)}">{escape(n)}</button>'
        for n in names
    )
    return f'<nav class="rayons" aria-label="Rayons">{chips}</nav>'


def _json_for_script(data: dict) -> str:
    """JSON sûr dans une balise <script> : un texte de commerçant ne peut pas la refermer."""
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _head(title: str, description: str, canonical: str, image_url: str | None, json_ld: dict, theme: str = "") -> str:
    image_meta = f'<meta property="og:image" content="{escape(image_url, quote=True)}">' if image_url else ""
    structured = '<script type="application/ld+json">' + _json_for_script(json_ld) + '</script>'
    return f'''
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description, quote=True)}">
<link rel="canonical" href="{escape(canonical, quote=True)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{escape(title, quote=True)}">
<meta property="og:description" content="{escape(description, quote=True)}">
<meta property="og:url" content="{escape(canonical, quote=True)}">
{image_meta}
{structured}
<meta name="theme-color" content="#ffffff">
<link rel="stylesheet" href="/shop/assets/storefront.css?v={ASSET_VERSION}">
{theme}
'''


def _hero(store: dict[str, Any], count: int) -> str:
    name = escape(str(store.get("display_name") or "Boutique"))
    banner = store.get("banner_url")
    img = f'<img class="hero-img" src="{escape(banner, quote=True)}" alt="">' if banner else ""
    description = store.get("description")
    desc_html = f'<p class="hero-desc">{escape(str(description))}</p>' if description else ""
    where = ", ".join(x for x in (store.get("address"), store.get("city")) if x)
    meta = [f"{count} produit{'s' if count > 1 else ''}"] if count else []
    if where:
        meta.append(where)
    meta_html = f'<p class="hero-meta">{escape(" · ".join(meta))}</p>' if meta else ""
    classes = "hero" + (" has-banner" if banner else "") + (" hero-light" if not banner and _is_light(_color(store.get("primary_color"), "#171717")) else "")
    return f'<section class="{classes}">{img}<div class="hero-body"><h1>{name}</h1>{desc_html}{meta_html}</div></section>'


_CART_BAR = (
    '<button id="cart-bar" class="cart-bar" type="button" hidden>'
    '<span id="cart-bar-count"></span><span>Voir le panier</span><strong id="cart-bar-total"></strong></button>'
)
_FOOTER = '<footer class="store-footer">Boutique propulsée par <strong>Whatzabi</strong></footer>'


def render_store_page(*, store: dict[str, Any], products: list[dict[str, Any]], base_url: str) -> str:
    slug = str(store["slug"])
    canonical = (store.get("canonical_domain") or f"{base_url}/shop/{slug}").rstrip("/")
    title = store.get("seo_title") or store.get("display_name") or "Boutique Whatzabi"
    description = store.get("seo_description") or store.get("description") or f"Découvrez les produits de {title}."
    json_ld = {
        "@context": "https://schema.org",
        "@type": store.get("schema_type") or "Store",
        "name": store.get("display_name"),
        "url": canonical,
        "description": description,
    }
    cards = []
    for product in products:
        product_slug = product.get("seo_slug") or f"produit-{product['id']}"
        product_url = f"/shop/{escape(slug)}/p/{escape(str(product_slug))}"
        image = product.get("image_url")
        if image:
            image_html = f'<img src="{escape(image, quote=True)}" alt="{escape(str(product["name"]), quote=True)}" loading="lazy">'
        else:
            initial = escape(str(product["name"]).strip()[:1].upper() or "·")
            image_html = f'<div class="product-placeholder" role="img" aria-label="Photo bientôt disponible"><span>{initial}</span></div>'
        disabled = "" if product.get("available") and product.get("price") is not None else "disabled"
        category = escape(str(product.get("category") or ""), quote=True)
        action = card_action(product, product_url) if product.get("service") else f'''<div class="card-actions" data-product-id="{int(product["id"])}">
      <button class="add-to-cart" data-product-id="{int(product["id"])}" {disabled}>Ajouter au panier</button>
      <div class="qty-stepper" hidden><button type="button" class="qty-minus" aria-label="Retirer une unité">−</button><span class="qty-value">0</span><button type="button" class="qty-plus" aria-label="Ajouter une unité">+</button></div>
    </div>'''
        cards.append(f'''
<article class="product-card" data-category="{category}">
  <a class="product-image" href="{product_url}">{image_html}</a>
  <div class="product-body">
    <a class="product-name" href="{product_url}">{escape(str(product["name"]))}</a>
    <div class="product-meta">
      <span class="product-price">{escape(shown_price(product, _money(product.get("price"), store.get("currency") or "XOF")))}</span>
      {"" if product.get("service") else _badge(product)}
    </div>
    {action}
  </div>
</article>
''')
    logo = store.get("logo_url")
    logo_html = f'<img class="store-logo" src="{escape(logo, quote=True)}" alt="Logo">' if logo else ""
    return f'''<!doctype html>
<html lang="fr">
<head>{_head(title, description, canonical, store.get("banner_url") or logo, json_ld, _theme_style(store))}{SERVICE_HEAD if any(p.get("service") for p in products) else ""}</head>
<body data-store-slug="{escape(slug, quote=True)}">
<header class="store-header on-home"><div class="header-inner">{logo_html}<div class="store-name">{escape(str(store.get("display_name") or "Boutique"))}</div><button id="cart-button" class="cart-button">Panier <span id="cart-count">0</span></button></div></header>
<main class="store-main">
{_hero(store, len(products))}
{_info_band(store)}
<section class="catalog-toolbar"><form method="get" action="/shop/{escape(slug)}"><input type="search" name="q" placeholder="Rechercher un produit"><button type="submit">Rechercher</button></form></section>
{_rayons(products)}
<section class="catalog-grid">{''.join(cards) if cards else '<p class="catalog-empty">Aucun produit publié pour le moment.</p>'}</section>
</main>
{_FOOTER}
{_CART_BAR}
<div id="toast" class="toast" hidden></div>
<script src="/shop/assets/storefront.js?v={ASSET_VERSION}" defer></script>
</body></html>'''


def render_product_page(*, store: dict[str, Any], product: dict[str, Any], base_url: str) -> str:
    slug = str(store["slug"])
    product_slug = product.get("seo_slug") or f"produit-{product['id']}"
    canonical = f"{base_url}/shop/{slug}/p/{product_slug}"
    title = product.get("seo_title") or product.get("name") or "Produit"
    description = product.get("seo_description") or product.get("description") or f"Découvrez {title}."
    image = product.get("image_url")
    currency = product.get("currency") or store.get("currency") or "XOF"
    price = product.get("price")
    json_ld = {"@context": "https://schema.org", "@type": "Product", "name": product.get("name"), "image": [image] if image else [], "description": description, "offers": {"@type": "Offer", "url": canonical, "priceCurrency": currency, "price": str(price) if price is not None else None, "availability": "https://schema.org/InStock" if product.get("available") else "https://schema.org/OutOfStock"}}
    initial = escape(str(product.get("name") or "").strip()[:1].upper() or "·")
    image_html = f'<img class="detail-image" src="{escape(image, quote=True)}" alt="{escape(str(product["name"]), quote=True)}">' if image else f'<div class="detail-placeholder" role="img" aria-label="Photo bientôt disponible"><span>{initial}</span></div>'
    disabled = "" if product.get("available") and price is not None else "disabled"
    service = product.get("service")
    if service:
        json_ld["@type"] = "Service"
        buying = service_block(product)
        state = ""
    else:
        buying = f'<button class="add-to-cart primary-action" data-product-id="{int(product["id"])}" {disabled}>Ajouter au panier</button>'
        low = '<p class="stock-note">Quantité limitée : le commerçant confirme votre commande avant préparation.</p>' if _availability_state(product) == "low_stock" else ""
        state = f'<div class="detail-stock">{_badge(product)}{low}</div>'
    ask_url = _whatsapp_url(store, f"Bonjour, je suis intéressé(e) par « {product.get('name') or ''} » ({canonical}).")
    ask = f'<a class="ask-whatsapp" href="{escape(ask_url, quote=True)}" rel="noopener" target="_blank">💬 Poser une question sur WhatsApp</a>' if ask_url else ""
    return f'''<!doctype html>
<html lang="fr">
<head>{_head(title, description, canonical, image, json_ld, _theme_style(store))}{SERVICE_HEAD if service else ""}</head>
<body data-store-slug="{escape(slug, quote=True)}">
<header class="store-header"><div class="header-inner"><a class="back-link" href="/shop/{escape(slug)}">← Boutique</a><div class="store-name">{escape(str(store.get("display_name") or ""))}</div><button id="cart-button" class="cart-button">Panier <span id="cart-count">0</span></button></div></header>
<main class="product-detail"><div class="detail-media">{image_html}</div><div class="detail-content"><h1>{escape(str(product.get("name") or ""))}</h1><div class="detail-price">{escape(shown_price(product, _money(price, currency)))}</div>{state}<p>{escape(str(product.get("description") or ""))}</p>{buying}{ask}</div></main>
{_FOOTER}
{_CART_BAR}
<div id="toast" class="toast" hidden></div>
<script src="/shop/assets/storefront.js?v={ASSET_VERSION}" defer></script>{SERVICE_SCRIPT if service else ""}
</body></html>'''