"""Service du bot WhatsApp : lecture seule sur la base de l'application.

Seuls la santé et le webhook sont servis. Pas de connexion commerçant, pas de
route d'administration, pas de tâche planifiée, pas de migration au démarrage.

Trois verrous : le module de réponse n'écrit rien, chaque connexion est ouverte
en lecture seule, et DATABASE_URL doit utiliser un compte limité à SELECT
(deploy/bot/role_lecture.sql).
"""
import os

from fastapi import FastAPI
from sqlalchemy import event

os.environ["WHATSAPP_READ_ONLY"] = "true"

from app.db.session import engine  # noqa: E402
from app.models import merchant as _merchant  # noqa: E402,F401
from app.routers.health import router as health_router  # noqa: E402
from app.routers.whatsapp_webhook import router as webhook_router  # noqa: E402


@event.listens_for(engine, "connect")
def _read_only_connection(connection, _record):
    previous, connection.autocommit = connection.autocommit, True
    with connection.cursor() as cursor:
        cursor.execute("SET default_transaction_read_only = on")
        cursor.execute("SET statement_timeout = '15s'")
    connection.autocommit = previous


app = FastAPI(title="Whatzabi bot", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(health_router)
app.include_router(webhook_router)
