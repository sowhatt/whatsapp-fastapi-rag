"""Modèles montrés par un métier de service : coiffures, vêtements, réalisations.

Un modèle a une photo, le lien d'une vidéo, ou les deux. Une vidéo reste sur TikTok, Instagram, YouTube ou
Facebook : elle n'est ni copiée ni chargée par la page, le client l'ouvre s'il le veut.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from sqlalchemy import Connection, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base
from app.domains.core.public.service_desk import merchant_trade, services_of
from app.domains.online.internal import media_service, media_storage
from app.domains.online.internal.models import OnlineStore
from app.models.product import Product

MAX_ITEMS = 30
TITLE_LENGTH = 80
# Hôtes acceptés, puis forme d'adresse d'une vidéo : le lien d'un profil ou d'un accueil est refusé.
_PLATFORMS = (
    ("TikTok", {"vm.tiktok.com", "vt.tiktok.com"}, re.compile(r"^/\w+/?$")),
    ("TikTok", {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}, re.compile(r"^/(@[\w.-]+/(video|photo)/\d+|t/\w+)/?$")),
    ("Instagram", {"instagram.com", "www.instagram.com"}, re.compile(r"^/([\w.]+/)?(p|reels?|tv|share(/(p|reel))?)/[\w-]+/?$")),
    ("YouTube", {"youtu.be"}, re.compile(r"^/[\w-]+/?$")),
    ("YouTube", {"youtube.com", "www.youtube.com", "m.youtube.com"}, re.compile(r"^/(watch|(shorts|live)/[\w-]+)/?$")),
    ("Facebook", {"fb.watch"}, re.compile(r"^/[\w-]+/?$")),
    ("Facebook", {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"},
     re.compile(r"^/(watch|reel/\d+|share/(v|r)/[\w-]+|[\w.-]+/videos/([\w.-]+/)?\d+)/?$")),
)


class OnlineGalleryItem(Base):
    __tablename__ = "online_gallery_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), index=True)
    title: Mapped[str] = mapped_column(String(TITLE_LENGTH))
    image_url: Mapped[str | None] = mapped_column(String(200), nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))


SCHEMA_SQL = (
    f"""
    CREATE TABLE IF NOT EXISTS online_gallery_items (
        id SERIAL PRIMARY KEY,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        title VARCHAR({TITLE_LENGTH}) NOT NULL,
        image_url VARCHAR(200) NULL,
        video_url VARCHAR(300) NULL,
        product_id INTEGER NULL REFERENCES products(id) ON DELETE SET NULL,
        position INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_online_gallery_items_merchant_id ON online_gallery_items (merchant_id)",
    "CREATE INDEX IF NOT EXISTS ix_online_gallery_items_product_id ON online_gallery_items (product_id)",
)


def install_gallery_schema(connection: Connection) -> None:
    for statement in SCHEMA_SQL:
        connection.execute(text(statement))


def clean_video_url(value: Any) -> str | None:
    """L'adresse utile de la vidéo, sans les paramètres de suivi (ils désignent la personne qui partage)."""
    raw = str(value or "").strip()
    if not raw:
        return None
    found = re.search(r"https?://\S+", raw)  # certaines applications copient une phrase avec le lien
    raw = found.group() if found else f"https://{raw}"
    try:
        parts = urlsplit(raw)
        plain = parts.username is None and parts.password is None and parts.port is None
    except ValueError:
        parts, plain = None, False
    if plain:
        host = (parts.hostname or "").lower()
        for _, hosts, path in _PLATFORMS:
            if host in hosts and path.match(parts.path):
                query = ""
                if parts.path.rstrip("/") == "/watch":
                    video = (parse_qs(parts.query).get("v") or [""])[0]
                    if not re.fullmatch(r"[\w-]{5,40}", video):
                        break
                    query = "?" + urlencode({"v": video})
                url = f"https://{host}{parts.path}{query}"
                if len(url) <= 300:
                    return url
    raise ValueError("Collez le lien d’une vidéo TikTok, Instagram, YouTube ou Facebook (bouton « Partager », puis « Copier le lien »).")


def platform_of(url: str | None) -> str | None:
    host = urlsplit(url or "").hostname
    return next((name for name, hosts, _ in _PLATFORMS if host in hosts), None)


def _rows(merchant_id: int, db: Session):
    return db.query(OnlineGalleryItem).filter(OnlineGalleryItem.merchant_id == merchant_id)


def _view(row: OnlineGalleryItem) -> dict[str, Any]:
    return {"id": row.id, "title": row.title, "image_url": row.image_url, "video_url": row.video_url,
            "platform": platform_of(row.video_url), "product_id": row.product_id}


def list_items(*, merchant_id: int, db: Session) -> list[dict[str, Any]]:
    rows = _rows(merchant_id, db).order_by(OnlineGalleryItem.position, OnlineGalleryItem.id.desc()).limit(MAX_ITEMS).all()
    return [_view(row) for row in rows]


def count_items(*, merchant_id: int, db: Session) -> int:
    return _rows(merchant_id, db).count()


def title_of(*, merchant_id: int, item_id: int | None, db: Session) -> str | None:
    """Nom du modèle choisi par un client ; None s'il a été retiré entre-temps ou n'est pas à cette boutique."""
    if item_id is None:
        return None
    row = _rows(merchant_id, db).filter(OnlineGalleryItem.id == item_id).first()
    return row.title if row else None


def service_choices(*, merchant_id: int, db: Session) -> list[dict[str, Any]]:
    ids = [pid for pid, info in services_of(merchant_id=merchant_id, db=db).items() if not info.is_quote_line]
    if not ids:
        return []
    rows = db.query(Product.id, Product.name).filter(Product.merchant_id == merchant_id, Product.id.in_(ids)).order_by(Product.name).all()
    return [{"id": pid, "name": name} for pid, name in rows]


def _get(store: OnlineStore, item_id: int, db: Session) -> OnlineGalleryItem:
    row = _rows(store.merchant_id, db).filter(OnlineGalleryItem.id == item_id).first()
    if row is None:
        raise LookupError("Ce modèle n’existe plus.")
    return row


def _first_position(merchant_id: int, db: Session) -> int:
    return (db.query(func.min(OnlineGalleryItem.position)).filter(OnlineGalleryItem.merchant_id == merchant_id).scalar() or 0) - 1


def save_item(*, store: OnlineStore, title: str, video_url: str | None, product_id: int | None, photo: str | None,
              db: Session, item_id: int | None = None, remove_photo: bool = False) -> dict[str, Any]:
    """Ajoute un modèle (il passe en premier) ou modifie celui qui est désigné."""
    if merchant_trade(merchant_id=store.merchant_id, db=db) is None:
        raise ValueError("Les modèles sont réservés aux métiers de service.")
    # Le verrou évite que deux envois simultanés dépassent la limite.
    db.query(OnlineStore.id).filter(OnlineStore.id == store.id).with_for_update().one()
    row = _get(store, item_id, db) if item_id is not None else None
    title = " ".join(str(title or "").split())[:TITLE_LENGTH]
    if not title:
        raise ValueError("Donnez un nom à ce modèle, par exemple « Nattes collées ».")
    video = clean_video_url(video_url)
    if product_id is not None and product_id not in {s["id"] for s in service_choices(merchant_id=store.merchant_id, db=db)}:
        raise ValueError("Service introuvable.")
    kept = row.image_url if row and not remove_photo else None
    if not (photo or kept or video):
        raise ValueError("Ajoutez une photo ou le lien d’une vidéo.")
    if row is None and count_items(merchant_id=store.merchant_id, db=db) >= MAX_ITEMS:
        raise ValueError(f"Vous montrez déjà {MAX_ITEMS} modèles. Retirez-en un pour en ajouter un autre.")
    new = media_service.put_photo(photo) if photo else None
    try:
        if row is None:
            row = OnlineGalleryItem(merchant_id=store.merchant_id, position=_first_position(store.merchant_id, db))
            db.add(row)
        old = row.image_url
        row.title, row.video_url, row.product_id = title, video, product_id
        row.image_url = new or kept
        db.commit()
    except Exception:
        db.rollback()
        media_service.forget_photo(new)
        raise
    if old != row.image_url:
        media_service.forget_photo(old)
    return _view(row)


def delete_item(*, store: OnlineStore, item_id: int, db: Session) -> None:
    row = _get(store, item_id, db)
    image = row.image_url
    db.delete(row)
    db.commit()
    media_service.forget_photo(image)


def put_first(*, store: OnlineStore, item_id: int, db: Session) -> None:
    row = _get(store, item_id, db)
    row.position = _first_position(store.merchant_id, db)
    db.commit()


def media_enabled() -> bool:
    return media_storage.get_storage() is not None
