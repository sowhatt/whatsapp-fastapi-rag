"""Textes et données structurées des boutiques enrichies (voir seo_rollout).

Fonctions pures. Rien n'est inventé : une information absente de la boutique est omise.
"""
from __future__ import annotations

from typing import Any


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _with_city(text: str, city: str) -> str:
    return text if not city or city.casefold() in text.casefold() else f"{text} à {city}"


def _shorten(text: str, limit: int = 160) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def _sentence(text: str) -> str:
    return text if not text or text[-1] in ".!?…" else text + "."


def money(value: int, currency: str) -> str:
    """Prix lisible : « 19 500 FCFA », avec des espaces insécables."""
    amount = f"{int(value):,}".replace(",", "\u00a0")
    return f"{amount}\u00a0{currency_label(currency)}"


def currency_label(currency: str) -> str:
    return "FCFA" if currency == "XOF" else currency


def category_title(store: dict[str, Any], category: str) -> str:
    return f"{_with_city(_clean(category), _clean(store.get('city')))} | {_clean(store.get('display_name'))}"


def category_text(store: dict[str, Any], products: list[dict[str, Any]]) -> str:
    """Phrase d'introduction d'un rayon, écrite à partir de ses produits : rien à saisir."""
    names = [_clean(p.get("name")) for p in products[:3]]
    text = _sentence(", ".join(names))
    prices = [p["price"] for p in products if p.get("price") is not None]
    if prices:
        currency = store.get("currency") or "XOF"
        low, high = min(prices), max(prices)
        text += (f" Prix de {money(low, currency)} à {money(high, currency)}." if low != high
                 else f" Prix : {money(low, currency)}.")
    if fulfilment(store):
        text += " " + _sentence(fulfilment(store))
    return text.strip()


def fulfilment(store: dict[str, Any]) -> str:
    capabilities = set(store.get("capabilities") or [])
    modes = [label for key, label in (("pickup", "retrait en boutique"), ("delivery", "livraison")) if key in capabilities]
    return " ou ".join(modes).capitalize()


def store_title(store: dict[str, Any]) -> str:
    name = _clean(store.get("display_name")) or "Boutique"
    custom = _clean(store.get("seo_title"))
    # La façade met le nom de la boutique par défaut : ce n'est pas un titre choisi.
    return custom if custom and custom != name else _with_city(name, _clean(store.get("city"))) + " | Boutique en ligne"


def store_description(store: dict[str, Any], products: list[dict[str, Any]]) -> str:
    custom, own = _clean(store.get("seo_description")), _clean(store.get("description"))
    if custom and custom != own:
        return custom
    parts = [_sentence(own)] if own else []
    parts.append(_sentence(_with_city(f"{_clean(store.get('display_name'))}, boutique en ligne", _clean(store.get("city")))))
    names = [_clean(p.get("name")) for p in products[:3]]
    if names:
        parts.append(_sentence(", ".join(names)))
    if fulfilment(store):
        parts.append(_sentence(fulfilment(store)))
    return _shorten(" ".join(parts))


def product_title(store: dict[str, Any], product: dict[str, Any]) -> str:
    name, custom = _clean(product.get("name")), _clean(product.get("seo_title"))
    if custom and custom != name:
        return custom
    return f"{_with_city(name, _clean(store.get('city')))} | {_clean(store.get('display_name'))}"


def product_description(store: dict[str, Any], product: dict[str, Any]) -> str:
    name, own = _clean(product.get("name")), _clean(product.get("description"))
    custom = _clean(product.get("seo_description"))
    if custom and custom not in (own, f"Achetez {name} en ligne.", f"Réservez {name} en ligne."):
        return custom
    price = product.get("price")
    offer = name + (f" à {money(price, product.get('currency') or 'XOF')}" if price is not None else "")
    offer += f" chez {_clean(store.get('display_name'))}"
    city = _clean(store.get("city"))
    if city:
        offer += f", {city}"
    parts = [_sentence(offer)]
    if own:
        parts.append(_sentence(own))
    service = product.get("service")
    how = f"{service['duration']}, {service['place_label'].lower()}" if service else fulfilment(store)
    if how:
        parts.append(_sentence(how))
    return _shorten(" ".join(parts))


def image_alt(store: dict[str, Any], product: dict[str, Any]) -> str:
    where = ", ".join(x for x in (_clean(store.get("display_name")), _clean(store.get("city"))) if x)
    return f"{_clean(product.get('name'))} – {where}" if where else _clean(product.get("name"))


def _absolute(url: Any, base_url: str) -> str | None:
    text = str(url or "")
    if text.startswith("/"):
        return base_url + text
    return text if text.startswith(("https://", "http://")) else None


def _place(store: dict[str, Any], url: str) -> dict[str, Any]:
    data: dict[str, Any] = {
        "@type": store.get("schema_type") or "Store",
        "@id": f"{url}#boutique",
        "name": store.get("display_name"),
        "url": url,
    }
    address = {
        "streetAddress": _clean(store.get("address")),
        "addressLocality": _clean(store.get("city")),
        "postalCode": _clean(store.get("postal_code")),
    }
    address = {key: value for key, value in address.items() if value}
    if address:
        data["address"] = {"@type": "PostalAddress", **address, "addressCountry": store.get("country_code") or "BJ"}
    phone = _clean(store.get("contact_whatsapp"))
    if phone:
        data["telephone"] = phone
    try:
        latitude, longitude = float(store["latitude"]), float(store["longitude"])
    except (KeyError, TypeError, ValueError):
        pass
    else:
        data["geo"] = {"@type": "GeoCoordinates", "latitude": latitude, "longitude": longitude}
    return data


def store_json_ld(store: dict[str, Any], *, url: str, base_url: str, description: str) -> dict[str, Any]:
    data = {"@context": "https://schema.org", **_place(store, url), "description": description}
    image = _absolute(store.get("banner_url") or store.get("logo_url"), base_url)
    if image:
        data["image"] = image
    return data


def product_json_ld(store: dict[str, Any], product: dict[str, Any], *, url: str, store_url: str,
                    base_url: str) -> dict[str, Any]:
    item: dict[str, Any] = {
        "@type": "Product",
        "name": product.get("name"),
        "description": _clean(product.get("description")) or product_description(store, product),
        "sku": str(product["id"]),
        "url": url,
    }
    images = [_absolute(url, base_url) for url in product.get("images") or [product.get("image_url")]]
    if any(images):
        item["image"] = [url for url in images if url]
    if product.get("category"):
        item["category"] = product["category"]
    # Google refuse une offre sans prix : « Prix sur demande » n'en produit pas.
    if product.get("price") is not None:
        item["offers"] = {
            "@type": "Offer",
            "url": url,
            "priceCurrency": product.get("currency") or store.get("currency") or "XOF",
            "price": str(product["price"]),
            "availability": "https://schema.org/" + ("InStock" if product.get("available") else "OutOfStock"),
            "seller": _place(store, store_url),
        }
    if product.get("service"):
        item["@type"] = "Service"
        del item["sku"]
        item["provider"] = _place(store, store_url)
    trail = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": store.get("display_name"), "item": store_url},
            {"@type": "ListItem", "position": 2, "name": product.get("name"), "item": url},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [item, trail]}
