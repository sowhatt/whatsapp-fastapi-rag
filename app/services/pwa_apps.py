"""Whatzabi Service : la même application, avec son nom, son icône, sa couleur et son accueil.

Un seul index.html et une seule feuille de style : la version « métiers de service » en est
dérivée à la volée, rien n'est à recopier quand l'application change.
"""
from __future__ import annotations

import colorsys
import re
from functools import lru_cache
from pathlib import Path

PWA_DIR = Path(__file__).resolve().parent.parent / "pwa"
SERVICES_COLOR = "#7a2a86"
_HUE = 292 / 360


def _tint(red: int, green: int, blue: int) -> tuple[int, int, int]:
    """Remplace le vert Whatzabi par la couleur des services ; les autres couleurs ne bougent pas."""
    hue, light, saturation = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
    if not 157 <= hue * 360 <= 185 or saturation < 0.02:
        return red, green, blue
    if saturation > 0.5 and light < 0.5:
        # Teintes vives (boutons, liens) : un violet lisible, blanc dessus à plus de 7:1.
        saturation, light = 0.52, min(light + 0.085, 0.40)
    else:
        saturation *= 0.8
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(_HUE, light, saturation))


def recolor(css: str) -> str:
    def hexa(match: re.Match) -> str:
        value = match.group(1)
        return "#%02x%02x%02x" % _tint(*(int(value[i:i + 2], 16) for i in (0, 2, 4)))

    def rgba(match: re.Match) -> str:
        return "rgba(%d,%d,%d," % _tint(*(int(v) for v in match.groups()))

    css = re.sub(r"#([0-9a-fA-F]{6})\b", hexa, css)
    return re.sub(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,", rgba, css)


@lru_cache(maxsize=None)
def services_css(name: str) -> str:
    return recolor((PWA_DIR / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def services_page() -> str:
    html = (PWA_DIR / "index.html").read_text(encoding="utf-8")
    for old, new in (
        ("<title>Whatzabi</title>", '<title>Whatzabi Service</title>\n  <meta name="apple-mobile-web-app-title" content="Whatzabi Service">\n'
                                    '  <link rel="apple-touch-icon" href="/auth/metiers-icon.png">\n  <link rel="icon" href="/auth/metiers-icon.svg">'),
        ("/auth/manifest.webmanifest", "/auth/metiers.webmanifest"),
        ('content="#0f766e"', f'content="{SERVICES_COLOR}"'),
        ("<body>", '<body data-app="services">'),
        ("<h1>Whatzabi</h1>", "<h1>Whatzabi Service</h1>"),
        ("Votre activité, partout.", "Vos rendez-vous, vos devis et votre caisse."),
    ):
        if html.count(old) != 1:
            raise RuntimeError(f"index.html a changé : {old!r} attendu une fois")
        html = html.replace(old, new)
    return re.sub(r'(/auth/(?:styles|express-sale)\.css\?v=[^"]+)"', r'\1&app=metiers"', html)
