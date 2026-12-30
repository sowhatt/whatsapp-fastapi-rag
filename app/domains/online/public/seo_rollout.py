"""Ouverture progressive du référencement, boutique par boutique.

Sans variable d'environnement, rien ne change pour aucune boutique.

    ONLINE_SEO_BASE_URL       adresse publique dédiée, ex. https://boutique.whatzabi.net
    ONLINE_SEO_SLUGS          boutiques qui reçoivent les pages enrichies (séparées par des virgules)
    ONLINE_NEW_LOOK_SINCE     date (AAAA-MM-JJ) : les boutiques ouvertes à partir de ce jour ont aussi ces pages,
                              à l'adresse visitée et cachées de Google
    ONLINE_SEO_INDEXED_SLUGS  parmi elles, celles que Google a le droit d'afficher (vide = aucune)
    ONLINE_HOME_REDIRECT_URL  où mène l'adresse dédiée sans nom de boutique (vide = page introuvable)

Sur l'adresse dédiée, tout est caché de Google sauf les boutiques de ONLINE_SEO_INDEXED_SLUGS.
Les pages cachées restent lisibles par les robots : c'est ainsi qu'ils voient la consigne « noindex ».
"""
from __future__ import annotations

import os
from datetime import date, datetime
from urllib.parse import urlsplit

DEMO_SLUG = "demo-whatzabi"
NOINDEX = {"X-Robots-Tag": "noindex, nofollow"}


def _slugs(name: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in (os.getenv(name) or "").split(",") if part.strip())


def seo_base_url() -> str | None:
    return (os.getenv("ONLINE_SEO_BASE_URL") or "").strip().rstrip("/") or None


def home_redirect_url() -> str | None:
    return (os.getenv("ONLINE_HOME_REDIRECT_URL") or "").strip() or None


def enriched_slugs() -> frozenset[str]:
    return _slugs("ONLINE_SEO_SLUGS")


def is_enriched(slug: str) -> bool:
    return slug.lower() in enriched_slugs()


def new_look_since() -> date | None:
    try:
        return date.fromisoformat((os.getenv("ONLINE_NEW_LOOK_SINCE") or "").strip())
    except ValueError:
        return None


def has_new_look(slug: str, created_at: datetime | None) -> bool:
    """Nouvelle présentation : boutiques choisies une à une, et toutes celles ouvertes depuis la date fixée."""
    since = new_look_since()
    return is_enriched(slug) or (since is not None and created_at is not None and created_at.date() >= since)


def is_indexable(slug: str) -> bool:
    """Une boutique ne s'ouvre à Google que si elle est enrichie ET explicitement autorisée."""
    return is_enriched(slug) and slug.lower() in _slugs("ONLINE_SEO_INDEXED_SLUGS")


def is_demo(slug: str) -> bool:
    return slug == DEMO_SLUG


def is_seo_host(host: str | None) -> bool:
    base = seo_base_url()
    if base is None or not host:
        return False
    return host.split(":")[0].strip().lower() == (urlsplit(base).hostname or "")
