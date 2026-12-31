"""Textes et données structurées des boutiques enrichies (voir seo_rollout).

Fonctions pures. Rien n'est inventé : une information absente de la boutique est omise.
"""
from __future__ import annotations

from typing import Any


# Métier du Shop -> type schema.org le plus précis qui existe, et mots que l'on tape dans Google.
TRADES = {
    "hairdressing": ("HairSalon", "Salon de coiffure"),
    "tailoring": ("LocalBusiness", "Atelier de couture"),
    "plumbing": ("Plumber", "Plomberie"),
    "other_service": ("LocalBusiness", ""),
}
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


# Ce que le métier montre : titre de la galerie, et le mot pour un seul.
_SHOWCASE = {"hairdressing": ("Nos modèles", "modèle"), "tailoring": ("Nos modèles", "modèle")}


def showcase(store: dict[str, Any]) -> tuple[str, str]:
    return _SHOWCASE.get((store.get("service") or {}).get("trade"), ("Nos réalisations", "réalisation"))


def model_alt(store: dict[str, Any], model: dict[str, Any]) -> str:
    where = ", ".join(x for x in (_clean(store.get("display_name")), _clean(store.get("city"))) if x)
    return f"{_clean(model['title'])} – {where}" if where else _clean(model["title"])


def activity(store: dict[str, Any]) -> str:
    service = store.get("service")
    return TRADES[service["trade"]][1] if service else ""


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
    if custom and custom != name:
        return custom
    if store.get("service"):
        what, city = activity(store), _clean(store.get("city"))
        if what:
            return f"{name} : {_with_city(what[0].lower() + what[1:], city)}"
        return _with_city(name, city) + (" | Réservation en ligne" if store["service"]["booking"] else "")
    return _with_city(name, _clean(store.get("city"))) + " | Boutique en ligne"


def store_description(store: dict[str, Any], products: list[dict[str, Any]]) -> str:
    custom, own = _clean(store.get("seo_description")), _clean(store.get("description"))
    if custom and custom != own:
        return custom
    if store.get("service"):
        return _shorten(_service_store_text(store, products))
    parts = [_sentence(own)] if own else []
    parts.append(_sentence(_with_city(f"{_clean(store.get('display_name'))}, boutique en ligne", _clean(store.get("city")))))
    names = [_clean(p.get("name")) for p in products[:3]]
    if names:
        parts.append(_sentence(", ".join(names)))
    if fulfilment(store):
        parts.append(_sentence(fulfilment(store)))
    return _shorten(" ".join(parts))


def _service_store_text(store: dict[str, Any], products: list[dict[str, Any]]) -> str:
    """Métier, lieu, prestations avec leur prix, réservation : ce que cherche une cliente dans Google."""
    place = _with_city(activity(store) or _clean(store.get("display_name")), _clean(store.get("city")))
    address = _clean(store.get("address"))
    parts = [_sentence(f"{place}, {address}" if address else place)]
    if store["service"]["booking"]:
        parts.append("Rendez-vous en ligne.")
    offers = [p for p in products if p.get("service")][:3]
    if offers:
        parts.append(_sentence(", ".join(
            _clean(p.get("name")) + (f" ({'dès ' if p['service']['price_from'] else ''}{money(p['price'], store.get('currency') or 'XOF')})" if p.get("price") is not None else "")
            for p in offers)))
    if _clean(store.get("description")):
        parts.append(_sentence(_clean(store.get("description"))))
    return " ".join(parts)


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
    if service and service["booking"]:
        parts.append("Réservez en ligne.")
    return _shorten(" ".join(parts))


def image_alt(store: dict[str, Any], product: dict[str, Any]) -> str:
    where = ", ".join(x for x in (_clean(store.get("display_name")), _clean(store.get("city"))) if x)
    return f"{_clean(product.get('name'))} – {where}" if where else _clean(product.get("name"))


def _absolute(url: Any, base_url: str) -> str | None:
    text = str(url or "")
    if text.startswith("/"):
        return base_url + text
    return text if text.startswith(("https://", "http://")) else None


def _hours(store: dict[str, Any]) -> list[dict[str, Any]]:
    hours = (store.get("service") or {}).get("hours")
    if not hours:
        return []
    clock = lambda minutes: f"{min(minutes, 1439) // 60:02d}:{min(minutes, 1439) % 60:02d}"  # noqa: E731
    return [{"@type": "OpeningHoursSpecification", "dayOfWeek": [_DAYS[int(d) - 1] for d in sorted(set(hours["open_days"]))],
             "opens": clock(hours["opens_at"]), "closes": clock(hours["closes_at"])}]


def _service_offers(store: dict[str, Any], products: list[dict[str, Any]], url: str) -> dict[str, Any]:
    """Prestations, prix et réservation en ligne, dans la fiche du commerce."""
    data: dict[str, Any] = {}
    offers = [p for p in products if p.get("service") and p.get("seo_slug")]
    prices = [p["price"] for p in offers if p.get("price") is not None]
    currency = store.get("currency") or "XOF"
    if prices:
        low, high = min(prices), max(prices)
        data["priceRange"] = money(low, currency) + (f" - {money(high, currency)}" if high != low else "")
    if offers:
        data["hasOfferCatalog"] = {"@type": "OfferCatalog", "name": "Prestations", "itemListElement": [{
            "@type": "Offer",
            "itemOffered": {"@type": "Service", "name": p.get("name"), "url": f"{url}/p/{p['seo_slug']}"},
            **_price(p, currency)} for p in offers]}
    if store["service"]["booking"] and offers:
        data["potentialAction"] = {"@type": "ReserveAction", "name": "Prendre rendez-vous", "target": f"{url}#prestation"}
    return data


def _price(product: dict[str, Any], currency: str) -> dict[str, Any]:
    if product.get("price") is None:
        return {}
    price = str(product["price"])
    if (product.get("service") or {}).get("price_from"):  # « à partir de » : un minimum, pas un prix ferme
        return {"priceSpecification": {"@type": "PriceSpecification", "minPrice": price, "priceCurrency": currency}}
    return {"price": price, "priceCurrency": currency}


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
        # La position prise sur place par le commerçant passe avant celle saisie dans l'espace en ligne.
        spot = (store.get("service") or {}).get("location") or {}
        if spot.get("latitude") is None:
            spot = store
        latitude, longitude = float(spot["latitude"]), float(spot["longitude"])
    except (KeyError, TypeError, ValueError):
        pass
    else:
        data["geo"] = {"@type": "GeoCoordinates", "latitude": latitude, "longitude": longitude}
    if _hours(store):
        data["openingHoursSpecification"] = _hours(store)
    return data


def store_json_ld(store: dict[str, Any], *, url: str, base_url: str, description: str,
                  products: list[dict[str, Any]] = ()) -> dict[str, Any]:
    data = {"@context": "https://schema.org", **_place(store, url), "description": description}
    if store.get("service"):
        data.update(_service_offers(store, products, url))
    models = [m["image_url"] for m in (store.get("service") or {}).get("models") or [] if m["image_url"]]
    images = [url for url in (_absolute(x, base_url) for x in (store.get("banner_url") or store.get("logo_url"), *models[:6])) if url]
    if images:
        data["image"] = images if len(images) > 1 else images[0]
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
        if activity(store):
            item["serviceType"] = activity(store)
        if _clean(store.get("city")):
            item["areaServed"] = {"@type": "City", "name": _clean(store.get("city"))}
        if item.get("offers") and product["service"]["price_from"]:
            currency = item["offers"].pop("priceCurrency")
            del item["offers"]["price"]
            item["offers"].update(_price(product, currency))
    trail = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": store.get("display_name"), "item": store_url},
            {"@type": "ListItem", "position": 2, "name": product.get("name"), "item": url},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [item, trail]}
