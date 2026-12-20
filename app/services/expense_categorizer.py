"""Reconnaissance de la catégorie d'une dépense, commune au scan de
justificatif, au bot WhatsApp et à la saisie dans la PWA.

Deux étapes :
1. normaliser ce que propose le modèle d'IA (majuscules, accents, synonymes :
   « Restauration », « restaurant », « Repas » → restauration) ;
2. si la catégorie reste inconnue ou vaut « autre », chercher des mots-clés
   dans le libellé, le nom du fournisseur et la note (contexte Bénin / Afrique
   de l'Ouest : maquis, zémidjan, SBEE, SONEB…).
"""
from __future__ import annotations

import re
import unicodedata

from app.services.expense_categories import OPERATING_EXPENSE_CATEGORY_CODES

# Mots-clés par catégorie (sans accents, en minuscules). L'ordre compte : la
# première catégorie trouvée gagne, du plus spécifique au plus général.
KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("carburant", (
        "carburant", "essence", "gasoil", "gazoil", "gas oil", "diesel", "super sans plomb",
        "station service", "station-service", "plein d", "total energies", "totalenergies",
        "oryx", "jny", "sonacop", "petrole", "lubrifiant",
    )),
    ("electricite", (
        "electricite", "sbee", "ceb", "cie ", "senelec", "courant", "facture electrique",
        "prepaye electricite", "compteur", "cash power", "groupe electrogene",
    )),
    ("eau", ("soneb", "sodeci", "facture d eau", "facture eau", "eau potable", "abonnement eau")),
    ("loyer", ("loyer", "bail", "location boutique", "location du local", "location magasin", "proprietaire du local")),
    ("salaire", ("salaire", "paie", "remuneration", "prime ", "avance sur salaire", "employe", "vendeuse", "gardien", "manoeuvre")),
    ("taxes", (
        "impot", "taxe", "dgi", "patente", "tva", "mairie", "douane", "cnss", "redevance",
        "licence", "timbre fiscal", "amende",
    )),
    ("livraison", ("livraison", "livreur", "coursier", "expedition", "envoi colis", "colis", "gozem livraison", "transitaire")),
    ("transport", (
        "transport", "taxi", "zem", "zemidjan", "moto taxi", "mototaxi", "tricycle", "bus",
        "billet", "gozem", "yango", "uber", "peage", "parking", "car ", "ticket de bus",
    )),
    ("restauration", (
        "restauration", "restaurant", "resto", "maquis", "buvette", "cafeteria", "cafe ",
        "repas", "dejeuner", "diner", "petit dejeuner", "traiteur", "cantine", "snack",
        "fast food", "fast-food", "pizzeria", "boulangerie", "patisserie", "rafraichissement",
        "boisson", "plat ", "menu", "addition", "table n", "couvert",
    )),
    ("fournitures", (
        "fourniture", "papeterie", "imprimerie", "impression", "photocopie", "cartouche",
        "encre", "rame", "stylo", "cahier", "sachet", "emballage", "carton vide", "sac plastique",
        "nettoyage", "detergent", "savon menage", "ampoule", "quincaillerie", "credit telephone",
        "recharge", "forfait internet", "internet",
    )),
]

# Ce que le modèle peut renvoyer à la place du code exact.
SYNONYMS = {
    "restaurant": "restauration", "repas": "restauration", "nourriture": "restauration",
    "food": "restauration", "meal": "restauration", "restaurants": "restauration",
    "electricity": "electricite", "electrique": "electricite", "energie": "electricite",
    "water": "eau", "rent": "loyer", "location": "loyer", "salary": "salaire", "salaires": "salaire",
    "fuel": "carburant", "essence": "carburant", "tax": "taxes", "taxe": "taxes", "impots": "taxes",
    "impot": "taxes", "delivery": "livraison", "supplies": "fournitures", "fourniture": "fournitures",
    "transports": "transport", "taxi": "transport", "other": "autre", "divers": "autre",
}


def _plain(value) -> str:
    text = re.sub(r"[’‘ʼ`'´]", " ", str(value or ""))  # apostrophes typographiques → espace
    text = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " " + re.sub(r"\s+", " ", text).strip() + " "


def normalize_category(raw) -> str | None:
    """Code de catégorie reconnu à partir de la proposition brute, sinon None."""
    key = _plain(raw).strip()
    if not key:
        return None
    if key in OPERATING_EXPENSE_CATEGORY_CODES:
        return key
    if key in SYNONYMS:
        return SYNONYMS[key]
    return None


def guess_from_text(*texts) -> str | None:
    """Catégorie déduite des mots du libellé, du fournisseur ou de la note."""
    haystack = _plain(" ".join(str(t) for t in texts if t))
    if not haystack.strip():
        return None
    for code, words in KEYWORDS:
        for word in words:
            plain = _plain(word)
            # Mot entier, au singulier ou au pluriel (« sachet » / « sachets »).
            if plain in haystack or plain[:-1] + "s " in haystack or plain[:-1] + "x " in haystack:
                return code
    return None


def categorize(raw=None, *texts) -> str:
    """Catégorie finale : proposition du modèle si elle est précise, sinon
    mots-clés, sinon « autre »."""
    proposed = normalize_category(raw)
    if proposed and proposed != "autre":
        return proposed
    return guess_from_text(*texts) or proposed or "autre"
