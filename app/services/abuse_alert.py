"""Alerte de scraping : détecte un volume anormal de requêtes par compte ou par IP.

Alerte seulement, jamais de blocage : une requête n'est jamais refusée ni ralentie ici.
Les compteurs vivent en mémoire (par processus) ; le journal des alertes est dans les logs
du serveur (« whatzabi.abuse ») et dans une liste récente en mémoire.
Réglages par variables d'environnement :
  SCRAPE_ALERT_ENABLED            "1" par défaut ; "0" désactive tout
  SCRAPE_ALERT_MAX_REQUESTS       300  requêtes au-delà desquelles on alerte
  SCRAPE_ALERT_WINDOW_SECONDS     300  fenêtre glissante
  SCRAPE_ALERT_COOLDOWN_SECONDS   3600 une seule alerte par clé et par délai
  SCRAPE_ALERT_MERCHANT_ID        commerçant dont les propriétaires/gérants reçoivent le push
Sans SCRAPE_ALERT_MERCHANT_ID ou sans clés VAPID, l'alerte reste dans les logs.
"""
import logging
import os
import re
import threading
import time
from collections import Counter, deque

import jwt

log = logging.getLogger("whatzabi.abuse")

MAX_KEYS = 5000
STATIC_EXT = (".js", ".css", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".webp", ".json", ".webmanifest", ".map", ".html", ".woff", ".woff2")
SKIP_PATHS = ("/health", "/health/db")

_lock = threading.Lock()
_hits: dict[str, deque] = {}
_paths: dict[str, Counter] = {}
_last_alert: dict[str, float] = {}
recent_alerts: deque = deque(maxlen=200)


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "") or default))
    except ValueError:
        return default


def enabled() -> bool:
    return (os.getenv("SCRAPE_ALERT_ENABLED", "1").strip() or "1") != "0"


def should_count(method: str, path: str) -> bool:
    if method == "OPTIONS" or path in SKIP_PATHS:
        return False
    return not path.lower().endswith(STATIC_EXT)


def client_ip(headers, fallback: str | None) -> str:
    forwarded = (headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return forwarded or fallback or "inconnue"


def account_key(authorization: str | None, ip: str) -> str:
    """Clé de comptage : le compte si le jeton se lit, sinon l'IP. La signature n'est pas vérifiée
    ici : la clé ne sert qu'à compter, l'authentification reste faite par les routes."""
    if authorization and authorization.lower().startswith("bearer "):
        try:
            data = jwt.decode(authorization[7:], options={"verify_signature": False, "verify_aud": False, "verify_exp": False})
            merchant = data.get("merchant_id") or data.get("sub")
            if merchant is not None:
                return f"compte:commerçant {merchant}:utilisateur {data.get('user_id', '?')}"
        except Exception:  # noqa: BLE001
            pass
    return f"ip:{ip}"


def _normalize(path: str) -> str:
    return re.sub(r"/\d+", "/{id}", path)


def record(key: str, path: str, ip: str, now: float | None = None) -> dict | None:
    """Compte une requête. Retourne les infos de l'alerte si le seuil vient d'être franchi."""
    if not enabled():
        return None
    now = time.monotonic() if now is None else now
    limit = _int_env("SCRAPE_ALERT_MAX_REQUESTS", 300)
    window = _int_env("SCRAPE_ALERT_WINDOW_SECONDS", 300)
    cooldown = _int_env("SCRAPE_ALERT_COOLDOWN_SECONDS", 3600)
    with _lock:
        if len(_hits) > MAX_KEYS:
            for stale in [k for k, q in _hits.items() if not q or now - q[-1] > window]:
                _hits.pop(stale, None)
                _paths.pop(stale, None)
        q = _hits.setdefault(key, deque())
        q.append(now)
        while q and now - q[0] > window:
            q.popleft()
        counter = _paths.setdefault(key, Counter())
        counter[_normalize(path)] += 1
        if len(counter) > 50:
            _paths[key] = counter = Counter(dict(counter.most_common(20)))
        if len(q) < limit:
            return None
        if now - _last_alert.get(key, -1e12) < cooldown:
            return None
        _last_alert[key] = now
        info = {
            "key": key, "ip": ip, "count": len(q), "window_seconds": window,
            "top_paths": counter.most_common(3), "at": time.time(),
        }
        recent_alerts.append(info)
        _paths[key] = Counter()
    log.warning("ALERTE SCRAPING %s : %s requêtes en %ss, ip=%s, routes=%s",
                key, info["count"], window, ip, info["top_paths"])
    return info


def push_alert(info: dict) -> None:
    """Prévient par push le commerçant désigné ; ne lève jamais d'exception."""
    try:
        raw = (os.getenv("SCRAPE_ALERT_MERCHANT_ID") or "").strip()
        if not raw.isdigit():
            return
        from app.services import push

        routes = ", ".join(f"{p} ×{n}" for p, n in info["top_paths"])
        push.notify_background(int(raw), {
            "title": "Alerte : volume anormal",
            "body": f"{info['key']} : {info['count']} requêtes en {info['window_seconds'] // 60} min. {routes}",
            "url": "/auth/app",
            "tag": "abuse-" + info["key"],
        })
    except Exception:  # noqa: BLE001
        log.exception("push_alert")


def reset() -> None:
    with _lock:
        _hits.clear()
        _paths.clear()
        _last_alert.clear()
        recent_alerts.clear()
