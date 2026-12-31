"""Auth V2 integration seam. No browser input is an identity credential."""
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domains.online.internal.models import OnlineStore
from app.shared.tenancy.rls import apply_rls_context


def _former_origin(request: Request) -> str | None:
    """Ancienne adresse encore ouverte (ONLINE_FORMER_BASE_URLS, séparées par des virgules), si la requête y arrive.

    Une icône posée sur un téléphone garde l'adresse du jour de son installation : l'espace commerçant doit
    continuer d'y fonctionner. Chaque adresse n'accepte que sa propre origine, jamais celle d'une autre.
    """
    host = (request.headers.get("host") or "").lower()
    for url in (os.getenv("ONLINE_FORMER_BASE_URLS") or "").split(","):
        parts = urlsplit(url.strip())
        if parts.scheme in {"http", "https"} and parts.netloc and parts.netloc.lower() == host:
            return f"{parts.scheme}://{parts.netloc.lower()}"
    return None


def expected_origin(request: Request) -> str:
    """Origine publique du service : ONLINE_PUBLIC_BASE_URL si définie (derrière un proxy TLS), sinon celle de la requête."""
    former = _former_origin(request)
    if former:
        return former
    configured = (os.getenv("ONLINE_PUBLIC_BASE_URL") or "").strip()
    if configured:
        parts = urlsplit(configured)
        if parts.scheme in {"http", "https"} and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return str(request.base_url).rstrip("/")


def is_secure(request: Request) -> bool:
    return expected_origin(request).startswith("https://") or request.headers.get("x-forwarded-proto") == "https"


@dataclass(frozen=True)
class MerchantIdentity:
    merchant_id: int
    subject: str
    role: str = "merchant"


class MerchantIdentityResolver:
    """Session commerçant en cookie HttpOnly (lien à usage unique). Aucun jeton côté JavaScript."""

    def __call__(self, request: Request, db: Session = Depends(get_db)) -> MerchantIdentity:
        from app.merchant.session_service import COOKIE_NAME, resolve_session

        row = resolve_session(secret=request.cookies.get(COOKIE_NAME), db=db)
        if row is None:
            raise HTTPException(401, "Connexion commerçant requise.")
        return MerchantIdentity(merchant_id=row.merchant_id, subject=f"session-{row.id}")


resolve_merchant_identity = MerchantIdentityResolver()


async def authorized_identity(
    request: Request,
    identity: MerchantIdentity = Depends(resolve_merchant_identity),
) -> MerchantIdentity:
    if identity.role != "merchant":
        raise HTTPException(403, "Accès commerçant requis.")
    if not identity.subject or type(identity.merchant_id) is not int or identity.merchant_id <= 0:
        raise HTTPException(401, "Connexion commerçant requise.")
    origin = expected_origin(request)
    if request.headers.get("origin") not in {None, origin} or request.headers.get("sec-fetch-site") not in {None, "same-origin", "none"}:
        raise HTTPException(403, "Origine de la requête refusée.")
    # Closed request contract: no tenant selector, including headers/body.
    allowed = {"/merchant-api/orders": {"limit", "offset", "order_id", "status"},
               "/merchant-api/customers": {"client"}}.get(request.url.path, set())
    if set(request.query_params) - allowed or any(
        key in request.headers for key in ("x-merchant-id", "x-tenant-id", "x-admin-token")
    ):
        raise HTTPException(400, "Paramètres non autorisés.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("origin") != origin or request.headers.get("x-merchant-request") != "1":
            raise HTTPException(403, "Origine de la requête refusée.")
        if request.headers.get("sec-fetch-site") not in {None, "same-origin"}:
            raise HTTPException(403, "Origine de la requête refusée.")
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(422, "Requête invalide.") from None
        path = request.url.path
        if path.endswith("/push-subscriptions"):
            fields = {"endpoint", "keys"}
        elif path.startswith("/merchant-api/orders/") and path.endswith(("/status", "/payment")):
            fields = {"status"}
        elif path == "/merchant-api/whatsapp-alert":
            fields = {"active", "phone"}
        elif path == "/merchant-api/photo-cutouts":
            fields = {"product_id"}
        elif path == "/merchant-api/photo-cutouts/batch":
            fields = {"product_ids"}
        elif path == "/merchant-api/photo-cutouts/decisions":
            fields = {"cutout_ids", "keep"}
        elif path.startswith("/merchant-api/photo-cutouts/"):
            fields = {"keep"}
        elif path.startswith("/merchant-api/media"):
            fields = {"kind", "product_id", "data"}
        elif path.startswith("/merchant-api/gallery") and request.method in {"POST", "PUT"} and not path.endswith("/first"):
            fields = {"title", "video_url", "product_id", "photo", "remove_photo"}
        elif path == "/merchant-api/store":
            fields = {"display_name", "description", "primary_color", "contact_whatsapp", "address", "city"}
        elif path.startswith("/merchant-api/catalog/") and not path.endswith("/publish-all"):
            fields = {"published", "stock_mode", "daily_quantity"}
        else:
            fields = set()
        if not isinstance(payload, dict) or set(payload) - fields:
            raise HTTPException(400, "Paramètres non autorisés.")
    return identity


@dataclass
class MerchantContext:
    identity: MerchantIdentity
    db: Session
    store: OnlineStore


def merchant_context(
    identity: MerchantIdentity = Depends(authorized_identity),
    db: Session = Depends(get_db),
) -> MerchantContext:
    apply_rls_context(db, merchant_id=identity.merchant_id)
    store = db.query(OnlineStore).filter(OnlineStore.merchant_id == identity.merchant_id).first()
    if store is None:
        raise HTTPException(404, "Votre boutique reste à configurer.")
    return MerchantContext(identity, db, store)
