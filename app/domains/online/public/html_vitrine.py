"""Pages des boutiques enrichies : grandes photos, rayons, WhatsApp.

Tout vient de ce que le commerçant a déjà saisi (nom, ville, produits, photos) : sans bannière,
l'accueil montre le nom de la boutique, puis les photos de ses trois premiers produits s'il y en a assez.
"""
from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import quote

from app.domains.online.internal.store_service import normalize_store_slug
from app.domains.online.public import seo_content, seo_rollout
from app.domains.online.public.demo_credits import CREDITS, LICENSE
from app.domains.online.public.html_service import (
    SERVICE_HEAD, SERVICE_SCRIPT, agenda_block, all_services, card_action, models_block, practical_block, service_block, shown_price,
)
from app.domains.online.public.html_storefront import (
    _CART_BAR, ASSET_VERSION, _availability_state, _badge, _head, _theme_style, _whatsapp_url,
)
from app.domains.online.public.vitrine_assets import VITRINE_VERSION

_WHATSAPP_ICON = (
    '<svg width="{0}" height="{0}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 21l1.7-5A8.6 8.6 0 1 1 8 19.3z"/>'
    '<path d="M9 9.2c0 3.2 2.6 5.8 5.8 5.8l.9-1.6-2-1-.8.8a4.500 4.500 0 0 1-2-2l.8-.8-1-2z" fill="currentColor" stroke="none"/></svg>'
)


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""), quote=True)


def category_slug(name: Any) -> str | None:
    try:
        return normalize_store_slug(str(name or ""))
    except ValueError:
        return None


def _price(product: dict[str, Any], store: dict[str, Any]) -> str:
    price = product.get("price")
    if price is None:
        return "Prix sur demande"
    return shown_price(product, seo_content.money(price, product.get("currency") or store.get("currency") or "XOF"))


def _chat_url(store: dict[str, Any], message: str) -> str | None:
    if seo_rollout.is_demo(str(store["slug"])):  # pas de vrai numéro : l'essai ouvre le choix du contact
        return f"https://wa.me/?text={quote(message, safe='')}"
    return _whatsapp_url(store, message)


def _where(store: dict[str, Any]) -> str:
    return ", ".join(str(x) for x in (store.get("address"), store.get("city")) if x)


def _picture(store: dict[str, Any], product: dict[str, Any], placeholder: str, attrs: str = "") -> str:
    if product.get("image_url"):
        return f'<img {attrs} src="{_e(product["image_url"])}" alt="{_e(seo_content.image_alt(store, product))}">'
    initial = _e(str(product.get("name") or "").strip()[:1].upper() or "·")
    return f'<div class="{placeholder}" role="img" aria-label="Photo bientôt disponible"><span>{initial}</span></div>'


def _card(store: dict[str, Any], product: dict[str, Any]) -> str:
    url = f"/shop/{_e(store['slug'])}/p/{_e(product.get('seo_slug') or '')}"
    product_id = int(product["id"])
    price = product.get("price")
    disabled = "" if product.get("available") and price is not None else "disabled"
    # « En stock » est l'état normal : on ne signale que ce qui change la décision.
    badge = "" if product.get("service") or _availability_state(product) == "in_stock" else _badge(product)
    action = card_action(product, url, bool((store.get("service") or {}).get("booking"))) if product.get("service") else f'''<div class="card-actions" data-product-id="{product_id}"><button class="add-to-cart" data-product-id="{product_id}" aria-label="Ajouter {_e(product["name"])} au panier" {disabled}>Ajouter</button>
<div class="qty-stepper" hidden><button type="button" class="qty-minus" aria-label="Retirer une unité">−</button><span class="qty-value">0</span><button type="button" class="qty-plus" aria-label="Ajouter une unité">+</button></div></div>'''
    return f'''<article class="product-card" data-price="{'' if price is None else int(price)}" data-available="{int(bool(product.get('available')))}">
<a class="product-image" href="{url}" tabindex="-1" aria-hidden="true">{_picture(store, product, "product-placeholder", 'loading="lazy"')}</a>
<div class="product-body"><a class="product-name" href="{url}">{_e(product["name"])}</a>
<div class="product-meta"><span class="product-price">{_e(_price(product, store))}</span>{badge}</div>
{action}</div></article>'''


def _credits(main: str) -> str:
    """La licence des photos libres demande de citer les auteurs de celles qui sont montrées."""
    shown = {name: credit for name, credit in CREDITS.items() if f"/shop/assets/demo/{name}.jpg" in main}
    if not shown:
        return ""
    rows = "".join(f'<li><a href="{_e(url)}" rel="noopener nofollow" target="_blank">{_e(name)}</a> : {_e(author)}</li>'
                   for name, (author, url) in shown.items())
    return (f'<details class="credits"><summary>Crédits photos</summary><p>Photos recadrées, sous licence '
            f'<a href="{LICENSE[1]}" rel="noopener nofollow" target="_blank">{LICENSE[0]}</a>.</p><ul>{rows}</ul></details>')


def _document(*, store: dict[str, Any], head: str, main: str, chat: str | None, query: str = "",
              products: list[dict[str, Any]] = ()) -> str:
    services, only_services = any(p.get("service") for p in products), all_services(products) and not query
    what = "Chercher une prestation" if only_services else "Chercher un produit"
    cart = "" if only_services else '<button id="cart-button" class="cart-button">Panier <span id="cart-count">0</span></button>'
    slug = _e(store["slug"])
    demo = '<p class="demo-strip">Boutique de démonstration : prix et stocks fictifs, aucune vente réelle. Marques montrées sans partenariat.</p>' if seo_rollout.is_demo(str(store["slug"])) else ""
    bubble = f'<a class="wa-float" href="{_e(chat)}" rel="noopener" target="_blank" aria-label="Écrire à la boutique sur WhatsApp">{_WHATSAPP_ICON.format(30)}</a>' if chat else ""
    label = _e(seo_content.currency_label(store.get("currency") or "XOF"))
    logo = f'<img class="store-logo" src="{_e(store["logo_url"])}" alt="">' if store.get("logo_url") else ""
    return f'''<!doctype html>
<html lang="fr">
<head>{head}<link rel="stylesheet" href="/shop/assets/vitrine.css?v={VITRINE_VERSION}">{SERVICE_HEAD if services or store.get("service") else ""}</head>
<body class="vitrine" data-store-slug="{slug}" data-currency-label="{label}">
{demo}<header class="store-header"><div class="header-inner">{logo}<a class="store-name" href="/shop/{slug}">{_e(store.get("display_name") or "Boutique")}</a>
<form class="search" method="get" action="/shop/{slug}" role="search"><input type="search" name="q" value="{_e(query)}" placeholder="{what}" aria-label="{what}"><button type="submit">Chercher</button></form>
{cart}{bubble}</div></header>
<main class="wrap">{main}</main>
<footer class="store-footer">Boutique propulsée par <strong>Whatzabi</strong>{_credits(main) if demo else ""}</footer>
{_CART_BAR}<div id="toast" class="toast" role="status" hidden></div>
<script src="/shop/assets/storefront.js?v={ASSET_VERSION}" defer></script><script src="/shop/assets/vitrine.js?v={VITRINE_VERSION}" defer></script>{SERVICE_SCRIPT if services else ""}
</body></html>'''


def _front_photos(store: dict[str, Any], products: list[dict[str, Any]], *, banner: bool) -> str:
    if banner and store.get("banner_url"):
        urls, kind = [store["banner_url"]], ""
    else:  # photos de produits : montrées entières, jamais coupées
        kind = " whole"
        urls = [p["image_url"] for p in products if p.get("image_url")][:3]
    # Une ou deux photos feraient passer un produit pour l'image de la boutique : le nom seul suffit.
    if not urls or (kind and len(urls) < 3):
        return ""
    return f'<div class="front-photos n{len(urls)}{kind}">' + "".join(f'<img src="{_e(url)}" alt="">' for url in urls) + "</div>"


def _shelf(store: dict[str, Any], categories: list[str], current: str | None, products: list[dict[str, Any]]) -> str:
    links = [(name, category_slug(name)) for name in categories]
    links = [(name, slug) for name, slug in links if slug]
    base = f"/shop/{_e(store['slug'])}"
    nav = ""
    if len(links) >= 2:
        here = ' aria-current="page"'
        nav = f'<nav aria-label="Rayons"><a href="{base}"{here if current is None else ""}>Tous</a>' + "".join(
            f'<a href="{base}/rayon/{slug}"{here if name == current else ""}>{_e(name)}</a>' for name, slug in links) + "</nav>"
    tools = ""
    if len(products) >= 2:
        # Une prestation n'est jamais « en rupture » : le filtre n'a de sens que pour des marchandises.
        tools = (f'<div class="tools"><label{" hidden" if all_services(products) else ""}><input type="checkbox" id="dispo"> En stock</label>'
                 '<label>Trier <select id="tri"><option value="">Choix de la boutique</option>'
                 '<option value="asc">Prix croissant</option><option value="desc">Prix décroissant</option></select></label></div>')
    return f'<div class="shelf">{nav}{tools}</div>' if nav or tools else ""


def render_vitrine(*, store: dict[str, Any], products: list[dict[str, Any]], categories: list[str], base_url: str,
                   category: str | None = None, query: str | None = None) -> str:
    """Accueil de la boutique, page d'un rayon (`category`) ou résultat de recherche (`query`)."""
    slug, name = str(store["slug"]), str(store.get("display_name") or "Boutique")
    store_url = (store.get("canonical_domain") or f"{base_url}/shop/{slug}").rstrip("/")
    noun = "prestation" if all_services(products) else "produit"
    count = f"{len(products)} {noun}{'s' if len(products) > 1 else ''}"
    if noun == "produit" and any(p.get("service") for p in products):
        count = f"{len(products)} prestations et produits"
    chat = _chat_url(store, f"Bonjour {name}, j'ai une question sur votre boutique.")
    if category:
        url = f"{base_url}/shop/{slug}/rayon/{category_slug(category)}"
        title, text = seo_content.category_title(store, category), seo_content.category_text(store, products)
        json_ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": name, "item": store_url},
            {"@type": "ListItem", "position": 2, "name": category, "item": url}]}
        description = text
        intro = f'<p class="path"><a href="/shop/{_e(slug)}">{_e(name)}</a> › {_e(category)}</p><h1>{_e(category)}{_e(" à " + store["city"]) if store.get("city") else ""}</h1><p>{_e(text)}</p>'
    else:
        url = store_url
        title, description = seo_content.store_title(store), seo_content.store_description(store, products)
        json_ld = seo_content.store_json_ld(store, url=url, base_url=base_url, description=description, products=products)
        intro = f'<h1>{_e(name)}</h1>'
        if seo_content.activity(store):  # le métier et la ville, en toutes lettres sur la page
            intro += f'<p class="place">{_e(seo_content.activity(store))}{_e(" à " + store["city"]) if store.get("city") else ""}</p>'
        if store.get("description"):
            intro += f'<p>{_e(store["description"])}</p>'
        place = " · ".join(x for x in (_where(store), "" if all_services(products) else seo_content.fulfilment(store)) if x)
        if place:
            intro += f'<p class="place">{_e(place)}</p>'
    agenda = agenda_block(store, products, lambda p: _price(p, store)) if not query and not category else ""
    models = models_block(store, products, lambda text: _chat_url(store, text), booking=bool(agenda)) if not query and not category else ""
    if query:
        front = f'<h1>{_e(count)} pour « {_e(query)} »</h1>'
    else:
        photos = _front_photos(store, products, banner=not category)
        actions = '<a class="btn btn-light" href="#prestation">Prendre rendez-vous</a>' if agenda else ""
        actions += f'<a class="btn btn-{"line" if agenda else "light"}" href="#produits">Voir {"les " if len(products) > 1 else ""}{count}</a>' if products else ""
        if chat:
            actions += f'<a class="btn btn-line" href="{_e(chat)}" rel="noopener" target="_blank">{_WHATSAPP_ICON.format(20)}Écrire sur WhatsApp</a>'
        front = f'<section class="front{"" if photos else " no-photo"}"><div class="front-text">{intro}<div class="actions">{actions}</div></div>{photos}</section>'
    empty = "Aucun produit ne correspond. Essayez un autre mot." if query else "Aucun produit publié pour le moment."
    grid = "".join(_card(store, p) for p in products) or f'<p class="catalog-empty">{empty}</p>'
    main = (front + models + agenda + _shelf(store, categories, category, products)
            + f'<section id="produits" class="catalog-grid" aria-label="Produits">{grid}</section>'
            + '<p id="aucun" class="catalog-empty" hidden>Aucun produit disponible en ce moment dans cette sélection.</p>'
            + (practical_block(store, _where(store)) if not query else ""))
    image = store.get("banner_url") or next((p["image_url"] for p in products if p.get("image_url")), None)
    image = image or next((m["image_url"] for m in (store.get("service") or {}).get("models") or [] if m["image_url"]), None)
    head = _head(title, description, url, seo_content._absolute(image, base_url), json_ld, _theme_style(store))
    return _document(store=store, head=head, main=main, chat=chat, query=query or "", products=products)


def _gallery(store: dict[str, Any], product: dict[str, Any]) -> str:
    """Photos à faire glisser ; les vignettes n'apparaissent qu'à partir de deux photos."""
    urls = product.get("images") or [product.get("image_url")]
    if len(urls) < 2:
        return f'<div class="gallery"><div class="detail-media">{_picture(store, product, "detail-placeholder", 'class="detail-image"')}</div></div>'
    alt = _e(seo_content.image_alt(store, product))
    slides = "".join(f'<img src="{_e(url)}" alt="{alt}, photo {n}">' for n, url in enumerate(urls, 1))
    thumbs = "".join(f'<button type="button" aria-label="Voir la photo {n}"{" aria-current=true" if n == 1 else ""}><img src="{_e(url)}" alt=""></button>'
                     for n, url in enumerate(urls, 1))
    return f'<div class="gallery"><div class="detail-media slides" tabindex="0" aria-label="Photos du produit">{slides}</div><div class="thumbs">{thumbs}</div></div>'


def render_vitrine_product(*, store: dict[str, Any], product: dict[str, Any], others: list[dict[str, Any]],
                           base_url: str) -> str:
    slug = str(store["slug"])
    url = f"{base_url}/shop/{slug}/p/{product.get('seo_slug') or 'produit-' + str(product['id'])}"
    store_url = (store.get("canonical_domain") or f"{base_url}/shop/{slug}").rstrip("/")
    chat = _chat_url(store, f"Bonjour, je suis intéressé(e) par « {product.get('name') or ''} » ({url}).")
    category, trail = product.get("category"), f'<a href="/shop/{_e(slug)}">{_e(store.get("display_name") or "Boutique")}</a> › '
    if category_slug(category):
        trail += f'<a href="/shop/{_e(slug)}/rayon/{category_slug(category)}">{_e(category)}</a> › '
    service = product.get("service")
    rows = (*service["details"], ("Adresse", _where(store) if service["place"] != "home" else None),
            ("Paiement", "Directement à la boutique")) if service else (
        ("Retrait", _where(store)),
        ("Livraison", "Possible, à voir avec la boutique" if "delivery" in (store.get("capabilities") or []) else None),
        ("Paiement", "À la livraison ou au retrait"))
    facts = "".join(f"<div><dt>{_e(label)}</dt><dd>{_e(value)}</dd></div>" for label, value in rows if value)
    low = '<p class="stock-note">Quantité limitée : le commerçant confirme votre commande avant préparation.</p>' if _availability_state(product) == "low_stock" else ""
    disabled = "" if product.get("available") and product.get("price") is not None else "disabled"
    links = f'<a href="{_e(chat)}" rel="noopener" target="_blank">{_WHATSAPP_ICON.format(20)}Écrire sur WhatsApp</a>' if chat else ""
    if category_slug(category):
        links += f'<a href="/shop/{_e(slug)}/rayon/{category_slug(category)}">Voir le rayon {_e(category)}</a>'
    links += f'<button type="button" id="partager" data-url="{_e(url)}">Partager</button>'
    unit = f'<p class="unit">Prix pour 1 {_e(str(product["unit"]).lower())}</p>' if product.get("unit") and not service else ""
    product_id = int(product["id"])
    text = f'<p class="text">{_e(product["description"])}</p>' if product.get("description") else ""
    others = sorted((o for o in others if o["id"] != product["id"] and o.get("seo_slug")),
                    key=lambda o: o.get("category") != category)[:4]
    more = (f'<section class="more"><h2>Aussi chez {_e(store.get("display_name") or "ce commerçant")}</h2>'
            f'<div class="catalog-grid">{"".join(_card(store, o) for o in others)}</div></section>') if others else ""
    buying = service_block(product) if service else f'''<div class="pick"><label for="quantite">Quantité</label><div><button type="button" data-step="-1" aria-label="Une unité de moins">−</button><input id="quantite" type="number" inputmode="numeric" min="1" max="999" value="1"><button type="button" data-step="1" aria-label="Une unité de plus">+</button></div></div>
<button class="add-to-cart primary-action" data-product-id="{product_id}" data-quantity-from="quantite" data-open-cart="1" {disabled}>Acheter maintenant</button>
<button class="add-to-cart second-action" data-product-id="{product_id}" data-quantity-from="quantite" {disabled}>Ajouter au panier</button>'''
    models = models_block(store, [product], lambda text: _chat_url(store, text), booking=False, product=product) if service else ""
    main = f'''<nav class="trail" aria-label="Fil d'Ariane">{trail}<span aria-current="page">{_e(product["name"])}</span></nav>
<div class="product">{_gallery(store, product)}
<div class="buy"><h1>{_e(product["name"])}</h1><p class="price">{_e(_price(product, store))}</p>{unit}{"" if service else _badge(product)}{low}{text}
{buying}
<dl class="facts">{facts}</dl><div class="links">{links}</div></div></div>{models}{more}'''
    json_ld = seo_content.product_json_ld(store, product, url=url, store_url=store_url, base_url=base_url)
    head = _head(seo_content.product_title(store, product), seo_content.product_description(store, product), url,
                 seo_content._absolute(product.get("image_url"), base_url), json_ld, _theme_style(store))
    return _document(store=store, head=head, main=main, chat=chat, products=[product, *others])
