"""Métiers de service : les champs que chaque métier fait apparaître.

Ce fichier est la seule liste à compléter pour ajouter un métier. Le choix fait dans
les paramètres (`merchants.business_type`) décide des champs de la fiche service, du
devis, de l'agenda et du formulaire de la boutique en ligne.

Un champ : key, label, type (text, textarea, select, number, date), et au besoin
options, unit, placeholder. `online` : le client le remplit lui-même en ligne.
Même contenu dans Shop et dans Online : modifier les deux.
"""
from __future__ import annotations

from datetime import date
from typing import Any

_WHERE = {"shop": "Chez vous", "home": "Chez le client", "both": "Les deux"}


def _field(key: str, label: str, kind: str = "text", **extra: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "type": kind, **extra}


TRADES: dict[str, dict[str, Any]] = {
    "hairdressing": {
        "label": "Coiffure",
        "icon": "💇",
        "example": "Ex. Tresses avec mèches",
        "places": {"shop": "Au salon", "home": "À domicile", "both": "Les deux"},
        "default_place": "shop",
        "default_minutes": 60,
        "price_from": False,
        "supply_example": "Ex. gel, mèches, shampoing",
        "supply_uses": "Pour combien de clientes ou clients ?",
        "service_fields": [
            _field("audience", "Pour qui ?", "select", options=["Tout le monde", "Femme", "Homme", "Enfant"]),
            _field("bring", "À apporter par la cliente ou le client", placeholder="Ex. ses mèches"),
        ],
        "quote_fields": [
            _field("style", "Coiffure souhaitée", placeholder="Ex. tresses collées pour un mariage", online=True),
            _field("hair_length", "Longueur des cheveux", "select", options=["Courts", "Mi-longs", "Longs"], online=True),
            _field("people", "Nombre de personnes", "number", online=True),
        ],
        "appointments": ["Rendez-vous"],
    },
    "tailoring": {
        "label": "Couture",
        "icon": "🧵",
        "example": "Ex. Robe sur mesure",
        "places": {"shop": "À l’atelier", "home": "À domicile", "both": "Les deux"},
        "default_place": "shop",
        "default_minutes": 240,
        "price_from": True,
        "supply_example": "Ex. tissu, fil, fermeture",
        "supply_uses": "Pour combien de pièces ?",
        "service_fields": [
            _field("fabric", "Tissu", "select", options=["Apporté par le client", "Fourni par l’atelier", "Au choix"]),
            _field("lead_days", "Délai de confection", "number", unit="jours"),
        ],
        "quote_fields": [
            _field("garment", "Vêtement à faire", placeholder="Ex. robe longue en wax", online=True),
            _field("fabric", "Tissu", "select", options=["Apporté par le client", "Fourni par l’atelier"], online=True),
            _field("chest", "Tour de poitrine", "number", unit="cm"),
            _field("waist", "Tour de taille", "number", unit="cm"),
            _field("hips", "Tour de hanches", "number", unit="cm"),
            _field("shoulders", "Largeur d’épaules", "number", unit="cm"),
            _field("sleeve", "Longueur de manche", "number", unit="cm"),
            _field("length", "Longueur du vêtement", "number", unit="cm"),
            _field("delivery_date", "À livrer pour le", "date", online=True),
        ],
        "appointments": ["Prise de mesures", "Essayage", "Livraison"],
        # Travail à délai : une commande acceptée avance d'étape en étape jusqu'à la livraison.
        "job": {"one": "tenue", "many": "tenues"},
        "stages": [
            {"key": "todo", "label": "À commencer", "client": "Votre commande est bien notée."},
            {"key": "doing", "label": "En couture", "client": "Votre tenue est en couture."},
            {"key": "fitting", "label": "À essayer", "client": "Votre tenue est prête pour l’essayage."},
            {"key": "ready", "label": "Prête", "client": "Votre tenue est prête, vous pouvez venir la chercher."},
            {"key": "delivered", "label": "Livrée", "client": "Votre tenue est livrée. Merci !"},
        ],
    },
    "plumbing": {
        "label": "Plomberie",
        "icon": "🔧",
        "example": "Ex. Réparer une fuite",
        "places": _WHERE,
        "default_place": "home",
        "default_minutes": 60,
        "price_from": True,
        "supply_example": "Ex. joint, tuyau, transport",
        "supply_uses": "Pour combien d’interventions ?",
        "service_fields": [
            _field("travel", "Déplacement", "select", options=["Compris dans le prix", "Facturé en plus"]),
            _field("warranty", "Garantie", placeholder="Ex. 3 mois sur la réparation"),
        ],
        "quote_fields": [
            _field("problem", "Travail à faire", "textarea", placeholder="Ex. fuite sous l’évier", online=True),
            _field("address", "Adresse de l’intervention", placeholder="Quartier, repère", online=True),
            _field("urgency", "Urgence", "select", options=["Dans la semaine", "Demain", "Aujourd’hui"], online=True),
        ],
        "appointments": ["Visite", "Intervention"],
    },
    "other_service": {
        "label": "Autre service",
        "icon": "🧰",
        "example": "Ex. Ménage, cours, réparation",
        "places": _WHERE,
        "default_place": "shop",
        "default_minutes": 60,
        "price_from": False,
        "supply_example": "Ex. fournitures, transport",
        "supply_uses": "Pour combien de clients ?",
        "service_fields": [],
        "quote_fields": [
            _field("problem", "Travail à faire", "textarea", placeholder="Décrivez le besoin", online=True),
            _field("address", "Adresse, si c’est chez le client", online=True),
        ],
        "appointments": ["Rendez-vous"],
    },
}

SERVICE_TYPES = tuple(TRADES)


def trade_of(business_type: str | None) -> str | None:
    return business_type if business_type in TRADES else None


def config_for(trade: str | None) -> dict[str, Any]:
    """Les champs du métier ; un commerce qui rend un service à l'occasion a la version générale."""
    return TRADES.get(trade or "", TRADES["other_service"])


def stages_of(trade: str | None) -> list[dict[str, str]]:
    """Étapes d'une commande ; vide pour un métier qui n'a pas de livraison à suivre."""
    return config_for(trade).get("stages", [])


def measure_fields(trade: str | None) -> list[dict[str, Any]]:
    """Les mesures du corps, gardées dans la fiche du client."""
    return [f for f in config_for(trade)["quote_fields"] if f["type"] == "number" and f.get("unit") == "cm"]


def clean_details(values: dict[str, Any] | None, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """Garde seulement les champs du métier, au bon format. ValueError si une valeur est impossible."""
    found: dict[str, Any] = {}
    for field in fields:
        raw = (values or {}).get(field["key"])
        if raw is None or str(raw).strip() == "":
            continue
        text = str(raw).strip()
        if field["type"] == "number":
            try:
                number = float(text.replace(",", "."))
            except ValueError as exc:
                raise ValueError(f"{field['label']} : indiquez un nombre.") from exc
            if not 0 <= number <= 1_000_000:
                raise ValueError(f"{field['label']} : ce nombre n’est pas possible.")
            found[field["key"]] = int(number) if number == int(number) else round(number, 2)
        elif field["type"] == "date":
            try:
                found[field["key"]] = date.fromisoformat(text).isoformat()
            except ValueError as exc:
                raise ValueError(f"{field['label']} : cette date n’est pas valable.") from exc
        elif field["type"] == "select":
            if text not in field["options"]:
                raise ValueError(f"{field['label']} : choisissez dans la liste.")
            found[field["key"]] = text
        else:
            found[field["key"]] = text[: 1000 if field["type"] == "textarea" else 200]
    return found


def readable_details(values: dict[str, Any] | None, fields: list[dict[str, Any]]) -> list[tuple[str, str]]:
    lines = []
    for field in fields:
        value = (values or {}).get(field["key"])
        if value in (None, ""):
            continue
        if field["type"] == "date":
            value = date.fromisoformat(value).strftime("%d/%m/%Y")
        lines.append((field["label"], f"{value} {field['unit']}" if field.get("unit") else str(value)))
    return lines
