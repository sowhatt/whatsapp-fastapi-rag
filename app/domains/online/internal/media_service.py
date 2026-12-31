"""Photos de la vitrine : logo, bannière et photo principale des produits.

Le navigateur du commerçant compresse l'image puis l'envoie en base64 (JSON) ; le serveur
contrôle le format réel (octets magiques), la taille, et l'appartenance au commerçant.
"""
from __future__ import annotations

import base64
import binascii
import re
from uuid import uuid4

from sqlalchemy.orm import Session

from app.domains.online.internal import media_storage
from app.domains.online.internal.catalog_models import OnlineProductImage
from app.domains.online.internal.models import OnlineStore
from app.models.product import Product

MAX_BYTES = 1_500_000
KINDS = {"logo", "banner", "product"}
KEY_RE = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp)$")
URL_PREFIX = "/shop/media/"


class MediaUnavailable(ValueError):
    pass


def _sniff(data: bytes) -> tuple[str, str]:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg", "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    raise ValueError("Format de photo non pris en charge (JPEG, PNG ou WebP).")


def _decode(data: str) -> bytes:
    raw = str(data or "")
    if "," in raw[:80]:
        raw = raw.split(",", 1)[1]
    if len(raw) > MAX_BYTES * 4 // 3 + 8:
        raise ValueError("Photo trop lourde : choisissez une image plus petite.")
    try:
        blob = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Photo illisible.") from None
    if not blob:
        raise ValueError("Photo illisible.")
    if len(blob) > MAX_BYTES:
        raise ValueError("Photo trop lourde : choisissez une image plus petite.")
    return blob


def _key_of(url: str | None) -> str | None:
    if url and url.startswith(URL_PREFIX) and KEY_RE.match(url[len(URL_PREFIX):]):
        return url[len(URL_PREFIX):]
    return None


def put_photo(data: str) -> str:
    """Contrôle et range une photo ; renvoie son adresse publique."""
    storage = media_storage.get_storage()
    if storage is None:
        raise MediaUnavailable("Les photos ne sont pas encore activées sur votre boutique.")
    blob = _decode(data)
    ext, content_type = _sniff(blob)
    key = f"{uuid4().hex}.{ext}"
    try:
        storage.put(key, blob, content_type)
    except media_storage.StorageError as exc:
        raise MediaUnavailable(str(exc)) from None
    return f"{URL_PREFIX}{key}"


def forget_photo(url: str | None) -> None:
    storage, key = media_storage.get_storage(), _key_of(url)
    if storage and key:
        storage.delete(key)


def save_image(*, store: OnlineStore, kind: str, data: str, product_id: int | None, db: Session) -> dict:
    if kind not in KINDS:
        raise ValueError("Type de photo inconnu.")
    storage = media_storage.get_storage()
    if storage is None:
        raise MediaUnavailable("Les photos ne sont pas encore activées sur votre boutique.")
    if kind == "product":
        if type(product_id) is not int or db.query(Product.id).filter(
                Product.id == product_id, Product.merchant_id == store.merchant_id).first() is None:
            raise ValueError("Produit introuvable.")
    url = put_photo(data)
    key = _key_of(url)
    old_keys: list[str] = []
    try:
        if kind == "product":
            for row in db.query(OnlineProductImage).filter(
                    OnlineProductImage.merchant_id == store.merchant_id, OnlineProductImage.product_id == product_id).all():
                if _key_of(row.image_url):
                    old_keys.append(_key_of(row.image_url))
                db.delete(row)
            db.add(OnlineProductImage(merchant_id=store.merchant_id, product_id=product_id,
                                      image_url=url, storage_key=key, is_primary=True, position=0))
        else:
            attr = "logo_url" if kind == "logo" else "banner_url"
            if _key_of(getattr(store, attr)):
                old_keys.append(_key_of(getattr(store, attr)))
            setattr(store, attr, url)
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    for old in old_keys:
        storage.delete(old)
    return {"image_url": url}


def remove_image(*, store: OnlineStore, kind: str, product_id: int | None, db: Session) -> None:
    if kind not in KINDS:
        raise ValueError("Type de photo inconnu.")
    old_keys: list[str] = []
    if kind == "product":
        for row in db.query(OnlineProductImage).filter(
                OnlineProductImage.merchant_id == store.merchant_id, OnlineProductImage.product_id == product_id).all():
            if _key_of(row.image_url):
                old_keys.append(_key_of(row.image_url))
            db.delete(row)
    else:
        attr = "logo_url" if kind == "logo" else "banner_url"
        if _key_of(getattr(store, attr)):
            old_keys.append(_key_of(getattr(store, attr)))
        setattr(store, attr, None)
    db.commit()
    storage = media_storage.get_storage()
    if storage:
        for key in old_keys:
            storage.delete(key)


def product_images(*, merchant_id: int, db: Session) -> dict[int, str]:
    rows = (db.query(OnlineProductImage.product_id, OnlineProductImage.image_url)
            .filter(OnlineProductImage.merchant_id == merchant_id)
            .order_by(OnlineProductImage.is_primary.desc(), OnlineProductImage.position, OnlineProductImage.id).all())
    out: dict[int, str] = {}
    for pid, url in rows:
        out.setdefault(pid, url)
    return out
