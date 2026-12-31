"""Couleurs d'une boutique : les mêmes pour la page publique et pour l'espace de gestion.

Les nuances sont calculées ici et non en CSS : un téléphone ancien, qui ignore « color-mix », les affiche aussi.
"""
from __future__ import annotations

import re

DEFAULT_BRAND = "#171717"
_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_INK = (22, 15, 10)
_WHITE = (255, 255, 255)


def safe_color(value, default: str = DEFAULT_BRAND) -> str:
    return value if isinstance(value, str) and _HEX_COLOR.match(value) else default


def _rgb(color: str) -> tuple[int, int, int]:
    value = color.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _mix(rgb, other, share: float) -> tuple[int, int, int]:
    return tuple(round(a * share + b * (1 - share)) for a, b in zip(rgb, other))


def is_light(color: str) -> bool:
    red, green, blue = _rgb(color)
    return (0.299 * red + 0.587 * green + 0.114 * blue) > 160


def contrast_with_white(rgb) -> float:
    linear = [c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 1.05 / (0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2] + 0.05)


def store_theme(primary_color) -> dict[str, str]:
    """brand : boutons ; on_brand : texte des boutons ; deep : grands aplats, texte blanc lisible ; tint : fond des choix actifs."""
    brand = safe_color(primary_color)
    rgb, share = _rgb(brand), 0.88
    deep = _mix(rgb, _INK, share)
    while contrast_with_white(deep) < 6 and share > 0.1:
        share -= 0.04
        deep = _mix(rgb, _INK, share)
    hexa = lambda c: "#%02x%02x%02x" % c
    return {"brand": brand, "on_brand": "#111111" if is_light(brand) else "#ffffff",
            "deep": hexa(deep), "tint": hexa(_mix(rgb, _WHITE, 0.09))}
