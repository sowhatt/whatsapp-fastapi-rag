"""Page d'une prestation : ce qui remplace « Ajouter au panier »."""
from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import quote_plus

from app.domains.online.public.seo_content import model_alt, showcase
from app.domains.online.public.service_assets import SERVICE_VERSION
from app.domains.online.public.service_requests import duration_label

SERVICE_HEAD = f'<link rel="stylesheet" href="/shop/assets/services.css?v={SERVICE_VERSION}">'
SERVICE_SCRIPT = f'<script src="/shop/assets/services.js?v={SERVICE_VERSION}" defer></script>'


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""), quote=True)


def shown_price(product: dict[str, Any], text: str) -> str:
    service = product.get("service")
    return f"À partir de {text}" if service and service["price_from"] and product.get("price") is not None else text


def all_services(products: list[dict[str, Any]]) -> bool:
    return bool(products) and all(p.get("service") for p in products)


def card_action(product: dict[str, Any], url: str, booking: bool = False) -> str:
    # Prix « à partir de » : la page propose d'abord un devis.
    quote_first = not booking or product["service"]["price_from"]
    label = "Voir" if quote_first else "Réserver"
    return (f'<p class="service-time">{duration_label(product["service"]["duration_minutes"])}</p>'
            f'<div class="card-actions"><a class="service-link" href="{url}{"" if quote_first else "#rdv"}" aria-label="{label} {_e(product["name"])}">{label}</a></div>')


def _field(field: dict[str, Any]) -> str:
    name = f'devis-{field["key"]}'
    label = field["label"] + (f' ({field["unit"]})' if field.get("unit") else "")
    common = f'id="{name}" data-field="{_e(field["key"])}"'
    hint = f' placeholder="{_e(field["placeholder"])}"' if field.get("placeholder") else ""
    if field["type"] == "select":
        control = f'<select {common}><option value="">Choisir</option>' + "".join(
            f"<option>{_e(o)}</option>" for o in field["options"]) + "</select>"
    elif field["type"] == "textarea":
        control = f'<textarea {common} maxlength="1000"{hint}></textarea>'
    elif field["type"] == "number":
        control = f'<input {common} type="number" inputmode="decimal" min="0" step="any"{hint}>'
    else:
        control = f'<input {common} type="{"date" if field["type"] == "date" else "text"}" maxlength="200"{hint}>'
    return f'<div><label for="{name}">{_e(label)}</label>{control}</div>'


def _person(prefix: str) -> str:
    return (f'<div><label for="{prefix}-nom">Votre nom</label><input id="{prefix}-nom" name="customer_name" autocomplete="name" maxlength="100" required></div>'
            f'<div><label for="{prefix}-tel">Votre téléphone</label><input id="{prefix}-tel" name="customer_phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="01 97 00 00 00" maxlength="30" required></div>'
            f'<div><label for="{prefix}-note">Précisions (facultatif)</label><textarea id="{prefix}-note" name="notes" maxlength="400"></textarea></div>'
            '<p class="error" role="alert" hidden></p>')


def _booking_form(*, title: str, hint: str, places: dict[str, str] | None, address: bool, picker: str = "", hidden: bool = True) -> str:
    choices = "".join(f'<label class="choice"><input type="radio" name="place" value="{k}" required{" checked" if k == "shop" else ""}><span>{_e(places[k])}</span></label>'
                      for k in ("shop", "home")) if places else ""
    where = f'<fieldset id="lieux"><legend>Où ?</legend><div class="service-places">{choices}</div></fieldset>' if places else ""
    home = ('<div id="adresse" hidden><label for="rdv-adresse">Votre adresse</label><input id="rdv-adresse" name="address" autocomplete="street-address" placeholder="Quartier, repère" maxlength="255"></div>'
            if address else "")
    return (f'<section id="rdv" class="service-form"{" hidden" if hidden else ""}><h2 tabindex="-1">{_e(title)}</h2><p class="hint">{_e(hint)}</p>'
            f'<form id="rdv-form">{picker}<fieldset><legend>Quel jour ?</legend><p id="jours-note" class="hint" role="status"></p><div id="jours" class="service-days"></div></fieldset>'
            '<fieldset id="heures" hidden><legend>À quelle heure ?</legend><div id="creneaux" class="service-times"></div></fieldset>'
            f'{where}{home}{_person("rdv")}<button class="send" type="submit">Envoyer la demande</button></form></section>')


def agenda_block(store: dict[str, Any], products: list[dict[str, Any]], price) -> str:
    """Accueil d'un commerce de service : l'agenda, ouvert sur les créneaux libres. Jamais les rendez-vous des autres."""
    service = store.get("service")
    offers = [p for p in products if p.get("service")]
    if not service or not service["booking"] or not offers:
        return ""
    options = "".join(
        f'<option value="{int(p["id"])}" data-place="{p["service"]["place"]}" data-info="{duration_label(p["service"]["duration_minutes"])} · {_e(price(p))}">{_e(p["name"])}</option>'
        for p in offers)
    picker = f'<div><label for="prestation-choisie">Quelle prestation ?</label><select id="prestation-choisie">{options}</select><p id="prestation-info" class="hint" role="status"></p></div>'
    kinds = {p["service"]["place"] for p in offers}
    form = _booking_form(title="Prendre rendez-vous", hint="Choisissez un créneau libre. La boutique confirme ensuite.",
                         places=service["places"] if "both" in kinds else None, address=kinds != {"shop"}, picker=picker, hidden=False)
    first = offers[0]
    return (f'<div id="prestation" class="home-agenda" data-home="1" data-product-id="{int(first["id"])}" data-place="{first["service"]["place"]}">'
            f'{form}</div>')


def models_block(store: dict[str, Any], products: list[dict[str, Any]], chat_url, *, booking: bool, product: dict[str, Any] | None = None) -> str:
    """Photos et vidéos du commerçant. « Je veux ce modèle » mène à l'agenda, au devis, ou à WhatsApp à défaut.

    `booking` : l'agenda est sur cette page. `product` : page d'une prestation, seuls ses modèles y sont.
    """
    models = (store.get("service") or {}).get("models") or []
    if product:
        models = [m for m in models if m["product_id"] == product["id"]]
    if not models:
        return ""
    title, word = showcase(store)
    want = "Je veux ce modèle" if word == "modèle" else "Je veux la même chose"
    services = {p["id"]: p for p in products if p.get("service")}
    cards = []
    for m in models:
        name, linked = _e(m["title"]), services.get(m["product_id"])
        quote_first = linked and linked["service"]["price_from"]
        attrs = f'data-model="{int(m["id"])}" data-title="{name}"'
        if product:
            s = product["service"]
            panel = "devis" if s["quote"] and (s["price_from"] or not s["booking"]) else "rdv" if s["booking"] else ""
            target = f'href="#{panel}" {attrs} data-panel="{panel}"' if panel else ""
        elif linked and (quote_first or not booking) and linked.get("seo_slug"):
            target = f'href="/shop/{_e(store["slug"])}/p/{_e(linked["seo_slug"])}?modele={int(m["id"])}"'
        elif booking:
            target = f'href="#prestation" {attrs}' + (f' data-product="{int(linked["id"])}"' if linked else "")
        else:
            target = ""
        if not target:
            chat = chat_url(f'Bonjour, je voudrais ce modèle : « {m["title"]} ».' if word == "modèle" else f'Bonjour, je voudrais la même chose que « {m["title"]} ».')
            target = f'href="{_e(chat)}" rel="noopener" target="_blank"' if chat else ""
        video = f'href="{_e(m["video_url"])}" rel="noopener nofollow" target="_blank"' if m["video_url"] else ""
        if m["image_url"]:
            shot = (f'<a class="model-shot" href="{_e(m["image_url"])}" data-zoom aria-label="Agrandir la photo : {name}">'
                    f'<img src="{_e(m["image_url"])}" alt="{_e(model_alt(store, m))}" loading="lazy"></a>')
        else:
            shot = f'<a class="model-shot video-only" {video} aria-label="Voir la vidéo sur {m["platform"]} : {name}"><span aria-hidden="true">▶</span></a>'
        cards.append(f'<li>{shot}<h3>{name}</h3>'
                     + (f'<p class="hint">{_e(linked["name"])}</p>' if linked and not product else "")
                     + (f'<a class="model-video" {video}>Voir la vidéo sur {m["platform"]}</a>' if video else "")
                     + (f'<a class="service-link" {target} aria-label="{want} : {name}">{want}</a>' if target else "") + "</li>")
    return (f'<section class="models" id="modeles"><h2>{title}</h2>'
            f'<ul class="model-strip" tabindex="0" aria-label="{title}">{"".join(cards)}</ul></section>')


def practical_block(store: dict[str, Any], where: str) -> str:
    """Infos pratiques : ce que l'on cherche avant de venir. Une information absente n'est pas écrite."""
    service = store.get("service")
    if not service:
        return ""
    rows = []
    place = service.get("location") or {}
    if place.get("latitude") is not None:
        way = f'https://www.google.com/maps/dir/?api=1&amp;destination={place["latitude"]:.6f},{place["longitude"]:.6f}'
        rows.append(("Adresse", "<br>".join(_e(x) for x in (where, place["landmark"]) if x)
                     + f'<a class="way" href="{way}" rel="noopener" target="_blank">Itinéraire</a>'))
    elif where or place.get("landmark"):
        there = quote_plus(f'{store.get("display_name") or ""} {where}'.strip())
        rows.append(("Adresse", "<br>".join([_e(x) for x in (where, place.get("landmark")) if x]
                     + ([f'<a href="https://www.google.com/maps/search/?api=1&amp;query={there}" rel="noopener" target="_blank">Voir sur la carte</a>'] if where else []))))
    if service["hours_text"]:
        rows.append(("Horaires", _e(service["hours_text"])))
    if service["booking"]:
        rows.append(("Rendez-vous", "En ligne, à toute heure. La boutique confirme ensuite."))
    rows.append(("Paiement", "Directement à la boutique"))
    return ('<section class="practical"><h2>Infos pratiques</h2><dl class="facts">'
            + "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in rows) + "</dl></section>")


def service_block(product: dict[str, Any]) -> str:
    """Durée et lieu, puis « Réserver » et « Demander un devis » avec leurs formulaires."""
    s = product["service"]
    facts = "".join(f"<li>{_e(x)}</li>" for x in (f'Durée : {s["duration"]}', s["place_label"]))
    buttons, panels = [], ""
    if s["booking"]:
        kind = s["appointment_kind"]
        label = "Réserver" if kind == "Rendez-vous" else f"Réserver : {kind.lower()}"
        buttons.append(("rdv", label))
        panels += _booking_form(title=kind, hint=f'Durée prévue : {s["appointment_duration"]}. La boutique confirme ensuite.',
                                places=s["places"] if s["place"] == "both" else None, address=s["place"] != "shop")
    if s["quote"]:
        entry = ("devis", "Demander un devis")
        buttons.insert(0, entry) if s["price_from"] else buttons.append(entry)
        panels += ('<section id="devis" class="service-form" hidden><h2 tabindex="-1">Demander un devis</h2><p class="hint">Décrivez votre besoin, la boutique vous répond avec un prix.</p>'
                   f'<form id="devis-form">{"".join(_field(f) for f in s["quote_fields"])}{_person("devis")}<button class="send" type="submit">Envoyer la demande</button></form></section>')
    actions = "".join(f'<button type="button" class="{"second" if n else "primary"}-action" aria-controls="{target}" aria-expanded="false">{_e(label)}</button>'
                      for n, (target, label) in enumerate(buttons))
    return (f'<ul class="service-facts">{facts}</ul><div id="prestation" data-product-id="{int(product["id"])}" data-place="{s["place"]}">'
            f'<div class="service-actions">{actions}</div>{panels}</div>')
