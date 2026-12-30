"""Appels de serveur à serveur vers Whatzabi Online (boutique en ligne du commerçant).

Éteint tant que WHATZABI_ONLINE_URL et ONLINE_SHOP_BRIDGE_KEY (32 caractères au moins) ne sont pas définies.
"""
import os

import requests

TIMEOUT = (3, 8)


class OnlineShopError(Exception):
    """Online n'a pas répondu comme prévu ; ``status`` vaut None si le service est injoignable."""

    def __init__(self, status: int | None):
        super().__init__(f"Online: {status}")
        self.status = status


def _config() -> tuple[str, str] | None:
    url = os.getenv("WHATZABI_ONLINE_URL", "").strip().rstrip("/")
    key = os.getenv("ONLINE_SHOP_BRIDGE_KEY", "").strip()
    if not url.startswith(("https://", "http://localhost", "http://127.0.0.1")) or len(key) < 32:
        return None
    return url, key


def enabled() -> bool:
    return _config() is not None


def _post(path: str, payload: dict) -> dict:
    config = _config()
    if config is None:
        raise OnlineShopError(None)
    url, key = config
    try:
        # Pas de redirection : la clé ne doit partir que vers l'adresse configurée.
        response = requests.post(f"{url}/shop-bridge/{path}", json=payload, timeout=TIMEOUT,
                                 headers={"X-Shop-Bridge-Key": key}, allow_redirects=False)
        if response.status_code != 200:
            raise OnlineShopError(response.status_code)
        body = response.json()
    except (requests.RequestException, ValueError):
        raise OnlineShopError(None) from None
    if not isinstance(body, dict):
        raise OnlineShopError(None)
    return body


def status(merchant_id: int) -> dict:
    return _post("status", {"merchant_id": merchant_id})


def access(merchant_id: int, *, create: bool) -> dict:
    body = _post("access", {"merchant_id": merchant_id, "create": create})
    # Le navigateur va suivre cette adresse : elle doit mener à notre propre site, nulle part ailleurs.
    if not str(body.get("login_url", "")).startswith(_config()[0] + "/merchant/connexion?"):
        raise OnlineShopError(None)
    return body
