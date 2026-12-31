"""Fond blanc automatique des photos produit (Photoroom) et crédits photo du commerçant.

Inactif tant que PHOTOROOM_API_KEY n'est pas renseignée : rien n'est lu ni affiché.
Un crédit n'est compté que lorsque le commerçant garde le résultat. Chaque essai coûte en
revanche une image à Whatzabi : le nombre d'essais est donc limité.

    PHOTOROOM_API_KEY          clé Photoroom
    PHOTOROOM_SANDBOX=1        mode d'essai de Photoroom : gratuit, avec filigrane
    ONLINE_CUTOUT_FREE         photos offertes par commerçant (5)
    ONLINE_CUTOUT_PACK_SIZE    photos par paquet (50)
    ONLINE_CUTOUT_PACK_PRICE   prix du paquet en FCFA (1000)
    ONLINE_CUTOUT_MONTHLY_MAX  essais par mois, tous commerçants confondus (900)
"""
from __future__ import annotations

import io
import logging
import os
from datetime import UTC, datetime
from uuid import uuid4

import requests
from sqlalchemy import Connection, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base
from app.domains.online.internal import media_service, media_storage
from app.domains.online.internal.catalog_models import OnlineProductImage
from app.domains.online.internal.models import OnlineStore
from app.shared.tenancy.rls import apply_rls_context

logger = logging.getLogger(__name__)
# Offre « Remove Background » : 0,02 $ l'image (l'autre adresse de Photoroom, v2/edit, est à 0,10 $).
ENDPOINT = "https://sdk.photoroom.com/v1/segment"
SIDE, MARGIN = 1000, 0.07
MAX_UNKEPT_PER_DAY, MAX_TRIES_PER_DAY = 5, 40
CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
UNAVAILABLE = "Le fond blanc est indisponible pour le moment. Réessayez plus tard : aucun crédit n’a été compté."


class CutoutUnavailable(RuntimeError):
    """Panne ou refus du prestataire : rien n'est compté au commerçant."""


class OnlinePhotoCutout(Base):
    __tablename__ = "online_photo_cutouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    source_key: Mapped[str] = mapped_column(String(100))
    result_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, kept, refused, failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: _now(), index=True)


class OnlinePhotoCredit(Base):
    __tablename__ = "online_photo_credits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    amount_fcfa: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: _now())


SCHEMA_SQL = (
    """
    CREATE TABLE IF NOT EXISTS online_photo_cutouts (
        id SERIAL PRIMARY KEY,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        product_id INTEGER NOT NULL REFERENCES products(id),
        source_key VARCHAR(100) NOT NULL,
        result_key VARCHAR(100) NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'pending',
        created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_online_photo_cutouts_merchant_id ON online_photo_cutouts (merchant_id)",
    "CREATE INDEX IF NOT EXISTS ix_online_photo_cutouts_created_at ON online_photo_cutouts (created_at)",
    """
    CREATE TABLE IF NOT EXISTS online_photo_credits (
        id SERIAL PRIMARY KEY,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        quantity INTEGER NOT NULL,
        amount_fcfa INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_online_photo_credits_merchant_id ON online_photo_credits (merchant_id)",
)


def install_photo_cutout_schema(connection: Connection) -> None:
    for statement in SCHEMA_SQL:
        connection.execute(text(statement))


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _setting(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name) or default))
    except ValueError:
        return default


def _api_key() -> str:
    key = (os.getenv("PHOTOROOM_API_KEY") or "").strip()
    if key and os.getenv("PHOTOROOM_SANDBOX") == "1" and not key.startswith("sandbox_"):
        key = f"sandbox_{key}"
    return key


def enabled() -> bool:
    return bool(_api_key()) and media_storage.get_storage() is not None


def credits_left(*, merchant_id: int, db: Session) -> int:
    bought = db.query(func.coalesce(func.sum(OnlinePhotoCredit.quantity), 0)).filter(
        OnlinePhotoCredit.merchant_id == merchant_id).scalar()
    used = _count(db, OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status == "kept")
    return max(0, _setting("ONLINE_CUTOUT_FREE", 5) + int(bought) - used)


def offer() -> dict:
    return {"pack_size": _setting("ONLINE_CUTOUT_PACK_SIZE", 50), "pack_price": _setting("ONLINE_CUTOUT_PACK_PRICE", 1000)}


def catalog_state(*, merchant_id: int, db: Session) -> tuple[dict, set[str]]:
    """Ce que l'appli affiche, et les photos qui ont déjà un fond blanc."""
    if not enabled():
        return {"enabled": False}, set()
    kept = db.query(OnlinePhotoCutout.result_key).filter(
        OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status == "kept").all()
    return ({"enabled": True, "left": credits_left(merchant_id=merchant_id, db=db), **offer()},
            {f"{media_service.URL_PREFIX}{key}" for (key,) in kept})


def _count(db: Session, *conditions) -> int:
    return db.query(func.count(OnlinePhotoCutout.id)).filter(*conditions).scalar() or 0


def _lock(*, merchant_id: int, db: Session) -> None:
    """Une seule opération sur les crédits d'un commerçant à la fois."""
    db.query(OnlineStore.id).filter(OnlineStore.merchant_id == merchant_id).with_for_update().first()


def _current_key(*, merchant_id: int, product_id: int, db: Session) -> str | None:
    url = media_service.product_images(merchant_id=merchant_id, db=db).get(product_id)
    return media_service._key_of(url)


def _call_provider(data: bytes, content_type: str) -> bytes:
    try:
        response = requests.post(ENDPOINT, headers={"x-api-key": _api_key(), "Accept": "image/png"},
                                 files={"image_file": ("photo", data, content_type)},
                                 data={"format": "png", "size": "medium", "crop": "true"}, timeout=25)
    except requests.RequestException as exc:
        logger.warning("Photoroom injoignable : %s", type(exc).__name__)
        raise CutoutUnavailable(UNAVAILABLE) from None
    if response.status_code != 200:
        # 402 : abonnement épuisé ; 403 : clé refusée. À traiter par Whatzabi, pas par le commerçant.
        logger.error("Photoroom a répondu %s", response.status_code)
        raise CutoutUnavailable(UNAVAILABLE)
    return response.content


def _on_white_square(cutout: bytes) -> bytes:
    """Produit centré sur un carré blanc : la vitrine affiche des images carrées et couperait le reste."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(cutout)) as opened:
            image = opened.convert("RGBA")
    except Exception as exc:  # noqa: BLE001 - Pillow lève des erreurs variées
        logger.error("Image Photoroom illisible : %s", type(exc).__name__)
        raise CutoutUnavailable(UNAVAILABLE) from None
    box = image.getchannel("A").getbbox()
    if box is None:
        raise ValueError("Aucun produit n’a été trouvé sur cette photo. Prenez-le seul, en entier, bien au centre.")
    image = image.crop(box)
    ratio = SIDE * (1 - 2 * MARGIN) / max(image.size)
    image = image.resize((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), Image.LANCZOS)
    square = Image.new("RGB", (SIDE, SIDE), "white")
    square.paste(image, ((SIDE - image.width) // 2, (SIDE - image.height) // 2), image)
    out = io.BytesIO()
    square.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def create_preview(*, merchant_id: int, product_id: int, db: Session) -> dict:
    """Fait un essai et renvoie l'avant/après. Aucun crédit n'est compté ici."""
    storage = media_storage.get_storage()
    if not enabled() or storage is None:
        raise ValueError("Le fond blanc n’est pas encore activé sur votre boutique.")
    _lock(merchant_id=merchant_id, db=db)
    source = _current_key(merchant_id=merchant_id, product_id=product_id, db=db)
    if source is None:
        raise ValueError("Ajoutez d’abord une photo à ce produit.")
    mine = OnlinePhotoCutout.merchant_id == merchant_id
    if _count(db, mine, OnlinePhotoCutout.result_key == source, OnlinePhotoCutout.status == "kept"):
        raise ValueError("Cette photo a déjà un fond blanc.")
    if credits_left(merchant_id=merchant_id, db=db) < 1:
        raise ValueError("Vous n’avez plus de crédit photo.")
    now = _now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    recent = (mine, OnlinePhotoCutout.created_at >= today)
    if (_count(db, *recent, OnlinePhotoCutout.status.in_(["pending", "refused"])) >= MAX_UNKEPT_PER_DAY
            or _count(db, *recent) >= MAX_TRIES_PER_DAY):
        raise ValueError("Vous avez fait beaucoup d’essais aujourd’hui. Réessayez demain, avec le produit seul et en entier sur la photo.")
    if _count(db, OnlinePhotoCutout.created_at >= today.replace(day=1), OnlinePhotoCutout.status != "failed") >= _setting("ONLINE_CUTOUT_MONTHLY_MAX", 900):
        logger.error("Fond blanc : limite mensuelle atteinte")
        raise CutoutUnavailable(UNAVAILABLE)
    abandoned = []
    for old in db.query(OnlinePhotoCutout).filter(mine, OnlinePhotoCutout.product_id == product_id,
                                                  OnlinePhotoCutout.status == "pending").all():
        old.status = "refused"
        if old.result_key:
            abandoned.append(old.result_key)
    row = OnlinePhotoCutout(merchant_id=merchant_id, product_id=product_id, source_key=source, status="pending", created_at=now)
    db.add(row)
    db.commit()  # l'essai est réservé, et la base n'est pas retenue pendant l'appel
    cutout_id = row.id
    for key in abandoned:
        storage.delete(key)

    key = f"{uuid4().hex}.jpg"
    error: Exception | None = None
    try:
        found = storage.get(source)
        if found is None:
            raise ValueError("Cette photo est introuvable. Ajoutez-la à nouveau.")
        # Le type vient du nom, contrôlé à l'envoi, et non du stockage.
        storage.put(key, _on_white_square(_call_provider(found[0], CONTENT_TYPES[source.rsplit(".", 1)[1]])), "image/jpeg")
    except media_storage.StorageError:
        error = CutoutUnavailable(UNAVAILABLE)
    except (CutoutUnavailable, ValueError) as exc:
        error = exc
    apply_rls_context(db, merchant_id=merchant_id)
    row = db.query(OnlinePhotoCutout).filter(OnlinePhotoCutout.id == cutout_id, mine).with_for_update().one()
    if error is not None:
        # Un produit introuvable a bien coûté une image : l'essai compte dans la limite du jour.
        row.status = "refused" if isinstance(error, ValueError) else "failed"
        db.commit()
        raise error
    if row.status != "pending":  # un autre essai a été lancé entre-temps pour ce produit
        db.commit()
        storage.delete(key)
        raise ValueError("Un autre essai est en cours pour ce produit.")
    row.result_key = key
    db.commit()
    return {"cutout_id": cutout_id, "before_url": f"{media_service.URL_PREFIX}{source}", "after_url": f"{media_service.URL_PREFIX}{key}"}


def decide(*, merchant_id: int, cutout_id: int, keep: bool, db: Session) -> dict:
    """Garder : la photo est remplacée et un crédit est compté. Refuser : rien ne change."""
    storage = media_storage.get_storage()
    _lock(merchant_id=merchant_id, db=db)
    row = db.query(OnlinePhotoCutout).filter(
        OnlinePhotoCutout.id == cutout_id, OnlinePhotoCutout.merchant_id == merchant_id).with_for_update().first()
    if row is None or row.result_key is None:
        raise ValueError("Essai introuvable.")
    result, product_id = row.result_key, row.product_id
    url = f"{media_service.URL_PREFIX}{result}"
    if row.status == "kept" and keep:  # réponse perdue par le réseau, demande renvoyée : ne pas compter deux fois
        return {"image_url": url, "left": credits_left(merchant_id=merchant_id, db=db)}
    if row.status != "pending":
        raise ValueError("Cet essai n’est plus disponible. Relancez le fond blanc.")
    to_delete = result
    if keep:
        if _current_key(merchant_id=merchant_id, product_id=product_id, db=db) != row.source_key:
            raise ValueError("La photo de ce produit a changé. Relancez le fond blanc.")
        if credits_left(merchant_id=merchant_id, db=db) < 1:
            raise ValueError("Vous n’avez plus de crédit photo.")
        image = db.query(OnlineProductImage).filter(
            OnlineProductImage.merchant_id == merchant_id, OnlineProductImage.product_id == product_id,
            OnlineProductImage.image_url == f"{media_service.URL_PREFIX}{row.source_key}").first()
        image.image_url, image.storage_key = url, result
        to_delete = row.source_key
    row.status = "kept" if keep else "refused"
    db.flush()
    left = credits_left(merchant_id=merchant_id, db=db)
    db.commit()
    if storage:
        storage.delete(to_delete)
    return {"image_url": url if keep else None, "left": left}


def add_credits(*, merchant_id: int, quantity: int, amount_fcfa: int, db: Session) -> int:
    """Crédits vendus (ou retirés pour corriger une erreur) par l'administration."""
    _lock(merchant_id=merchant_id, db=db)
    if quantity < 0 and credits_left(merchant_id=merchant_id, db=db) + quantity < 0:
        raise ValueError("Ce commerçant n’a pas autant de crédits à retirer.")
    db.add(OnlinePhotoCredit(merchant_id=merchant_id, quantity=quantity, amount_fcfa=amount_fcfa))
    db.flush()
    left = credits_left(merchant_id=merchant_id, db=db)
    db.commit()
    return left
