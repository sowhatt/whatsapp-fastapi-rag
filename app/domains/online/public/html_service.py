"""Page d'une prestation : ce qui remplace « Ajouter au panier »."""
from __future__ import annotations

from html import escape
from typing import Any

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


def card_action(product: dict[str, Any], url: str) -> str:
    return (f'<p class="service-time">{duration_label(product["service"]["duration_minutes"])}</p>'
            f'<div class="card-actions"><a class="service-link" href="{url}" aria-label="Voir {_e(product["name"])}">Voir</a></div>')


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


def service_block(product: dict[str, Any]) -> str:
    """Durée et lieu, puis « Réserver » et « Demander un devis » avec leurs formulaires."""
    s = product["service"]
    facts = "".join(f"<li>{_e(x)}</li>" for x in (f'Durée : {s["duration"]}', s["place_label"]))
    buttons, panels = [], ""
    if s["booking"]:
        kind = s["appointment_kind"]
        label = "Réserver" if kind == "Rendez-vous" else f"Réserver : {kind.lower()}"
        buttons.append(("rdv", label))
        places = "".join(f'<label class="choice"><input type="radio" name="place" value="{k}" required{" checked" if k == "shop" else ""}><span>{_e(s["places"][k])}</span></label>'
                         for k in ("shop", "home")) if s["place"] == "both" else ""
        places = f'<fieldset><legend>Où ?</legend><div class="service-places">{places}</div></fieldset>' if places else ""
        address = ('<div id="adresse" hidden><label for="rdv-adresse">Votre adresse</label><input id="rdv-adresse" name="address" autocomplete="street-address" placeholder="Quartier, repère" maxlength="255"></div>'
                   if s["place"] != "shop" else "")
        panels += (f'<section id="rdv" class="service-form" hidden><h2 tabindex="-1">{_e(kind)}</h2><p class="hint">Durée prévue : {_e(s["appointment_duration"])}. La boutique confirme ensuite.</p>'
                   '<form id="rdv-form"><fieldset><legend>Quel jour ?</legend><p id="jours-note" class="hint" role="status"></p><div id="jours" class="service-days"></div></fieldset>'
                   '<fieldset id="heures" hidden><legend>À quelle heure ?</legend><div id="creneaux" class="service-times"></div></fieldset>'
                   f'{places}{address}{_person("rdv")}<button class="send" type="submit">Envoyer la demande</button></form></section>')
    if s["quote"]:
        entry = ("devis", "Demander un devis")
        buttons.insert(0, entry) if s["price_from"] else buttons.append(entry)
        panels += ('<section id="devis" class="service-form" hidden><h2 tabindex="-1">Demander un devis</h2><p class="hint">Décrivez votre besoin, la boutique vous répond avec un prix.</p>'
                   f'<form id="devis-form">{"".join(_field(f) for f in s["quote_fields"])}{_person("devis")}<button class="send" type="submit">Envoyer la demande</button></form></section>')
    actions = "".join(f'<button type="button" class="{"second" if n else "primary"}-action" aria-controls="{target}" aria-expanded="false">{_e(label)}</button>'
                      for n, (target, label) in enumerate(buttons))
    return (f'<ul class="service-facts">{facts}</ul><div id="prestation" data-product-id="{int(product["id"])}" data-place="{s["place"]}">'
            f'<div class="service-actions">{actions}</div>{panels}</div>')
