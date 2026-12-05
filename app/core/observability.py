"""Initialisation de Sentry (suivi des erreurs).

Sentry reste désactivé tant que la variable d'environnement ``SENTRY_DSN``
n'est pas définie : en local et dans les tests, rien n'est envoyé.

Variables lues (toutes optionnelles) :
- SENTRY_DSN : DSN du projet Sentry (à définir dans Railway, jamais dans le code).
- SENTRY_ENVIRONMENT : nom de l'environnement (sinon APP_ENV, sinon
  RAILWAY_ENVIRONMENT_NAME, sinon "development").
- SENTRY_RELEASE : version déployée (sinon RAILWAY_GIT_COMMIT_SHA si présent).
- SENTRY_TRACES_SAMPLE_RATE : part des requêtes tracées pour la performance
  (0.1 par défaut, soit 10 % des requêtes ; 0 pour désactiver).

Ce qui n'est jamais envoyé : IP, cookies, en-têtes d'authentification, corps
des requêtes, paramètres d'URL, et prompts/réponses OpenAI
(``send_default_pii=False``). Les logs applicatifs ne servent que de contexte
(breadcrumbs) et les ``logger.error`` deviennent des événements.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

# En-têtes et champs qui ne doivent jamais partir chez Sentry.
_SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-admin-token",
    "x-hub-signature",
    "x-hub-signature-256",
}

_initialized = False


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("%s invalide (%r), valeur par défaut %s utilisée", name, raw, default)
        return default
    return min(max(value, 0.0), 1.0)


def _scrub_event(event, hint):
    """Retire les en-têtes sensibles, les cookies et le corps des requêtes."""
    request = event.get("request")
    if isinstance(request, dict):
        headers = request.get("headers")
        if isinstance(headers, dict):
            for key in list(headers):
                if key.lower() in _SENSITIVE_HEADERS:
                    headers[key] = "[Filtered]"
        request.pop("cookies", None)
        # Les corps de requête contiennent des numéros WhatsApp, des montants
        # et des noms de clients : on ne les envoie pas.
        request.pop("data", None)
        # Le webhook WhatsApp passe son jeton de vérification en paramètre d'URL.
        request.pop("query_string", None)
    return event


def init_sentry(service: str) -> bool:
    """Active Sentry pour ce processus. Renvoie True si Sentry est actif."""
    global _initialized
    if _initialized:
        return True

    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False

    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - dépendance absente
        logger.warning("SENTRY_DSN est défini mais sentry-sdk n'est pas installé")
        return False

    environment = (
        os.getenv("SENTRY_ENVIRONMENT")
        or os.getenv("APP_ENV")
        or os.getenv("RAILWAY_ENVIRONMENT_NAME")
        or "development"
    )
    release = os.getenv("SENTRY_RELEASE") or os.getenv("RAILWAY_GIT_COMMIT_SHA") or None

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        traces_sample_rate=_float_env("SENTRY_TRACES_SAMPLE_RATE", 0.1),
        # Pas d'IP, de cookies ni d'utilisateur envoyés par défaut.
        send_default_pii=False,
        max_request_body_size="never",
        before_send=_scrub_event,
        _experiments={"agent_setup_complete": True},
    )
    sentry_sdk.set_tag("service", service)
    _initialized = True
    logger.info("Sentry actif (service=%s, environment=%s)", service, environment)
    return True


def capture_exception(exc: BaseException) -> None:
    """Envoie une exception à Sentry si Sentry est actif, sinon ne fait rien."""
    if not _initialized:
        return
    import sentry_sdk

    sentry_sdk.capture_exception(exc)
