"""Fond blanc automatique des photos produit (Photoroom) et crédits photo du commerçant.

Inactif tant que PHOTOROOM_API_KEY n'est pas renseignée : rien n'est lu ni affiché.
Un crédit n'est compté que lorsque le commerçant garde le résultat. Chaque essai coûte en
revanche une image à Whatzabi : les refus sont donc limités (voir _refusals_exhausted).

Un essai seul est fait pendant la requête. Un lot est mis en file (« queued ») et traité par
run_worker(), dans le service web : le commerçant peut quitter l'écran, et un redémarrage
reprend la file.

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
import threading
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import requests
from PIL import Image, ImageChops, ImageFilter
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
SPECK = 0.01  # sous 1 % du plus grand morceau, un morceau isolé est effacé
SIDE, MARGIN = 1000, 0.07
MAX_BATCH = 100
FREE_REFUSALS, KEPT_PER_EXTRA_REFUSAL, REFUSAL_DAYS = 10, 4, 30
STALE_AFTER, MAX_ATTEMPTS = timedelta(minutes=5), 3
WAITING, REFUSALS = ("queued", "running"), ("refused", "empty")
CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
UNAVAILABLE = "Le fond blanc est indisponible pour le moment. Réessayez plus tard : aucun crédit n’a été compté."


class CutoutUnavailable(RuntimeError):
    """Panne ou refus du prestataire : rien n'est compté au commerçant."""

    def __init__(self, message: str = "", *, retry: bool = False):
        super().__init__(message)
        self.retry = retry


class OnlinePhotoCutout(Base):
    __tablename__ = "online_photo_cutouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    source_key: Mapped[str] = mapped_column(String(100))
    result_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # queued → running → pending (résultat prêt, à choisir) → kept ou refused ; failed : panne ; empty : aucun produit vu.
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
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
    "ALTER TABLE online_photo_cutouts ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE online_photo_cutouts ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMP NULL",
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


def enabled_for(*, merchant_id: int, db: Session) -> bool:
    """ONLINE_CUTOUT_SLUGS : adresses des boutiques qui ont le fond blanc, ou « * » pour toutes. Vide : aucune."""
    slugs = {slug.strip() for slug in (os.getenv("ONLINE_CUTOUT_SLUGS") or "").split(",") if slug.strip()}
    if not slugs or not enabled():
        return False
    return "*" in slugs or db.query(OnlineStore.id).filter(
        OnlineStore.merchant_id == merchant_id, OnlineStore.slug.in_(slugs)).first() is not None


def credits_left(*, merchant_id: int, db: Session) -> int:
    bought = db.query(func.coalesce(func.sum(OnlinePhotoCredit.quantity), 0)).filter(
        OnlinePhotoCredit.merchant_id == merchant_id).scalar()
    used = _count(db, OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status == "kept")
    return max(0, _setting("ONLINE_CUTOUT_FREE", 5) + int(bought) - used)


def offer() -> dict:
    return {"pack_size": _setting("ONLINE_CUTOUT_PACK_SIZE", 50), "pack_price": _setting("ONLINE_CUTOUT_PACK_PRICE", 1000)}


def catalog_state(*, merchant_id: int, db: Session) -> tuple[dict, set[str]]:
    """Ce que l'appli affiche, et les photos qui ont déjà un fond blanc."""
    if not enabled_for(merchant_id=merchant_id, db=db):
        return {"enabled": False}, set()
    kept = db.query(OnlinePhotoCutout.result_key).filter(
        OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status == "kept").all()
    mine = OnlinePhotoCutout.merchant_id == merchant_id
    return ({"enabled": True, "left": credits_left(merchant_id=merchant_id, db=db), **offer(),
             "waiting": _count(db, mine, OnlinePhotoCutout.status.in_(WAITING)),
             "ready": _count(db, mine, OnlinePhotoCutout.status == "pending", OnlinePhotoCutout.result_key.isnot(None))},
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
        raise CutoutUnavailable(UNAVAILABLE, retry=True) from None
    if response.status_code != 200:
        # 402 : abonnement épuisé ; 403 : clé refusée. À traiter par Whatzabi, pas par le commerçant.
        logger.error("Photoroom a répondu %s", response.status_code)
        raise CutoutUnavailable(UNAVAILABLE, retry=response.status_code == 429 or response.status_code >= 500)
    return response.content


def _without_specks(alpha: Image.Image) -> Image.Image:
    """Efface les miettes laissées loin du produit : elles se voient, et elles décentrent la photo."""
    small = alpha.copy()
    small.thumbnail((200, 200), Image.BOX)
    width, height = small.size
    todo = {i for i, value in enumerate(small.tobytes()) if value > 8}
    groups: list[list[int]] = []
    while todo:
        group = [todo.pop()]
        for i in group:  # la liste grandit pendant le parcours
            x, y = i % width, i // width
            for near_y in range(max(0, y - 1), min(height, y + 2)):
                for near_x in range(max(0, x - 1), min(width, x + 2)):
                    near = near_y * width + near_x
                    if near in todo:
                        todo.remove(near)
                        group.append(near)
        groups.append(group)
    if len(groups) < 2:
        return alpha
    least = max(map(len, groups)) * SPECK
    keep = bytearray(width * height)
    for group in groups:
        if len(group) >= least:
            for i in group:
                keep[i] = 255
    mask = Image.frombytes("L", (width, height), bytes(keep)).filter(ImageFilter.MaxFilter(3))
    return ImageChops.darker(alpha, mask.resize(alpha.size, Image.NEAREST))


def _on_white_square(cutout: bytes) -> bytes:
    """Produit centré sur un carré blanc : la vitrine affiche des images carrées et couperait le reste."""
    try:
        with Image.open(io.BytesIO(cutout)) as opened:
            image = opened.convert("RGBA")
    except Exception as exc:  # noqa: BLE001 - Pillow lève des erreurs variées
        logger.error("Image Photoroom illisible : %s", type(exc).__name__)
        raise CutoutUnavailable(UNAVAILABLE) from None
    image.putalpha(_without_specks(image.getchannel("A")))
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


def _refusals_exhausted(*, merchant_id: int, db: Session) -> bool:
    """Un refus est gratuit pour le commerçant mais coûte une image : 10 par mois, plus 1 pour 4 photos gardées."""
    recent = (OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.created_at >= _now() - timedelta(days=REFUSAL_DAYS))
    kept = _count(db, *recent, OnlinePhotoCutout.status == "kept")
    return _count(db, *recent, OnlinePhotoCutout.status.in_(REFUSALS)) >= FREE_REFUSALS + kept // KEPT_PER_EXTRA_REFUSAL


def _check_limits(*, merchant_id: int, wanted: int, db: Session) -> None:
    mine = OnlinePhotoCutout.merchant_id == merchant_id
    left = credits_left(merchant_id=merchant_id, db=db)
    if left < 1:
        raise ValueError("Vous n’avez plus de crédit photo.")
    # Les résultats qui attendent un choix réservent leur crédit : on ne lance jamais plus que ce qui peut être gardé.
    open_ = _count(db, mine, OnlinePhotoCutout.status.in_((*WAITING, "pending")))
    if open_ + wanted > left:
        raise ValueError(f"Il vous reste {left} crédit{'s' if left > 1 else ''}"
                         + (f", dont {open_} pour des photos en cours ou à vérifier" if open_ else "") + ". Choisissez moins de photos.")
    if _refusals_exhausted(merchant_id=merchant_id, db=db):
        raise ValueError("Vous avez refusé beaucoup de photos ce mois-ci. Contactez Whatzabi pour continuer. "
                         "Pour un bon résultat, prenez un seul produit, en entier et bien au centre.")
    month = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if _count(db, OnlinePhotoCutout.created_at >= month, OnlinePhotoCutout.status != "failed") + wanted > _setting("ONLINE_CUTOUT_MONTHLY_MAX", 900):
        logger.error("Fond blanc : limite mensuelle atteinte")
        raise CutoutUnavailable(UNAVAILABLE)


def _require_storage(*, merchant_id: int, db: Session):
    storage = media_storage.get_storage()
    if storage is None or not enabled_for(merchant_id=merchant_id, db=db):
        raise ValueError("Le fond blanc n’est pas encore activé sur votre boutique.")
    return storage


def _kept_keys(*, merchant_id: int, db: Session) -> set[str]:
    return {key for (key,) in db.query(OnlinePhotoCutout.result_key).filter(
        OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status == "kept").all()}


def _run(*, cutout_id: int, merchant_id: int, source: str, expected: str, db: Session, storage) -> str:
    """Appelle le prestataire hors transaction, puis enregistre le résultat. Renvoie la clé de la nouvelle photo."""
    key = f"{uuid4().hex}.jpg"
    error: Exception | None = None
    try:
        found = storage.get(source)
        if found is None:
            raise CutoutUnavailable("Cette photo est introuvable. Ajoutez-la à nouveau.")
        # Le type vient du nom, contrôlé à l'envoi, et non du stockage.
        storage.put(key, _on_white_square(_call_provider(found[0], CONTENT_TYPES[source.rsplit(".", 1)[1]])), "image/jpeg")
    except media_storage.StorageError:
        error = CutoutUnavailable(UNAVAILABLE, retry=True)
    except (CutoutUnavailable, ValueError) as exc:
        error = exc
    except Exception as exc:  # noqa: BLE001 - une ligne ne doit jamais rester « en cours »
        logger.error("Fond blanc : erreur inattendue %s", type(exc).__name__)
        error = CutoutUnavailable(UNAVAILABLE)
    apply_rls_context(db, merchant_id=merchant_id)
    row = db.query(OnlinePhotoCutout).filter(OnlinePhotoCutout.id == cutout_id).with_for_update().one()
    if row.status != expected or row.result_key is not None:  # remplacé ou repris entre-temps
        db.commit()
        if error is None:
            storage.delete(key)
        raise ValueError("Un autre essai est en cours pour ce produit.")
    if error is None:
        row.status, row.result_key = "pending", key
    elif isinstance(error, ValueError):
        row.status = "empty"  # aucun produit vu : l'essai a bien coûté une image
    elif error.retry and expected == "running" and row.attempts < MAX_ATTEMPTS:
        row.status = "queued"
    else:
        row.status = "failed"
    db.commit()
    if error is not None:
        raise error
    return key


def create_preview(*, merchant_id: int, product_id: int, db: Session) -> dict:
    """Fait un essai et renvoie l'avant/après. Aucun crédit n'est compté ici."""
    storage = _require_storage(merchant_id=merchant_id, db=db)
    _lock(merchant_id=merchant_id, db=db)
    source = _current_key(merchant_id=merchant_id, product_id=product_id, db=db)
    if source is None:
        raise ValueError("Ajoutez d’abord une photo à ce produit.")
    if source in _kept_keys(merchant_id=merchant_id, db=db):
        raise ValueError("Cette photo a déjà un fond blanc.")
    of_product = (OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.product_id == product_id)
    if _count(db, *of_product, OnlinePhotoCutout.status.in_(WAITING)):
        raise ValueError("Cette photo est déjà en cours de traitement.")
    abandoned = []
    for old in db.query(OnlinePhotoCutout).filter(*of_product, OnlinePhotoCutout.status == "pending").all():
        old.status = "refused"
        if old.result_key:
            abandoned.append(old.result_key)
    db.flush()
    _check_limits(merchant_id=merchant_id, wanted=1, db=db)
    row = OnlinePhotoCutout(merchant_id=merchant_id, product_id=product_id, source_key=source, status="pending", created_at=_now())
    db.add(row)
    db.commit()  # l'essai est réservé, et la base n'est pas retenue pendant l'appel
    cutout_id = row.id
    for old_key in abandoned:
        storage.delete(old_key)
    key = _run(cutout_id=cutout_id, merchant_id=merchant_id, source=source, expected="pending", db=db, storage=storage)
    return {"cutout_id": cutout_id, "before_url": f"{media_service.URL_PREFIX}{source}", "after_url": f"{media_service.URL_PREFIX}{key}"}


_wake = threading.Event()


def enqueue(*, merchant_id: int, product_ids: list[int], db: Session) -> int:
    """Met un lot en file. Tout ou rien : le commerçant sait exactement ce qui est lancé."""
    _require_storage(merchant_id=merchant_id, db=db)
    wanted = sorted(set(product_ids))
    if not wanted:
        raise ValueError("Choisissez au moins une photo.")
    if len(wanted) > MAX_BATCH:
        raise ValueError(f"Choisissez {MAX_BATCH} photos au plus à la fois.")
    _lock(merchant_id=merchant_id, db=db)
    images = media_service.product_images(merchant_id=merchant_id, db=db)
    done = _kept_keys(merchant_id=merchant_id, db=db)
    busy = {pid for (pid,) in db.query(OnlinePhotoCutout.product_id).filter(
        OnlinePhotoCutout.merchant_id == merchant_id, OnlinePhotoCutout.status.in_((*WAITING, "pending"))).all()}
    sources = {pid: media_service._key_of(images.get(pid)) for pid in wanted}
    if any(key is None or key in done or pid in busy for pid, key in sources.items()):
        raise ValueError("Une des photos choisies a changé ou est déjà traitée. Actualisez la page.")
    _check_limits(merchant_id=merchant_id, wanted=len(wanted), db=db)
    now = _now()
    db.add_all([OnlinePhotoCutout(merchant_id=merchant_id, product_id=pid, source_key=key, status="queued", created_at=now)
                for pid, key in sources.items()])
    db.commit()
    _wake.set()
    return len(wanted)


def process_next(*, db: Session) -> bool:
    """Traite une photo de la file. Renvoie False quand la file est vide."""
    storage = media_storage.get_storage()
    if storage is None or not enabled():
        return False
    now = _now()
    # Lignes laissées « en cours » par un redémarrage du service.
    db.query(OnlinePhotoCutout).filter(OnlinePhotoCutout.status == "running", OnlinePhotoCutout.claimed_at < now - STALE_AFTER,
                                       OnlinePhotoCutout.attempts >= MAX_ATTEMPTS).update({"status": "failed"}, synchronize_session=False)
    stale = (OnlinePhotoCutout.status == "running") & (OnlinePhotoCutout.claimed_at < now - STALE_AFTER)
    row = (db.query(OnlinePhotoCutout).filter((OnlinePhotoCutout.status == "queued") | stale)
           .order_by(OnlinePhotoCutout.attempts, OnlinePhotoCutout.id).with_for_update(skip_locked=True).first())
    if row is None:
        db.commit()
        return False
    row.status, row.claimed_at, row.attempts = "running", now, row.attempts + 1
    cutout_id, merchant_id, source, attempt = row.id, row.merchant_id, row.source_key, row.attempts
    db.commit()
    if attempt > 1:
        time.sleep(min(2 ** attempt, 8))
    try:
        _run(cutout_id=cutout_id, merchant_id=merchant_id, source=source, expected="running", db=db, storage=storage)
    except (CutoutUnavailable, ValueError):
        db.rollback()  # le résultat est déjà inscrit sur la ligne
    return True


def run_worker(session_factory, stop: threading.Event) -> None:
    while not stop.is_set():
        _wake.clear()
        try:
            with session_factory() as db:
                while not stop.is_set() and process_next(db=db):
                    pass
        except Exception:  # noqa: BLE001 - une panne de la base ne doit pas arrêter la file
            logger.exception("Fond blanc : file interrompue")
        _wake.wait(30)


def start_worker(session_factory) -> threading.Event | None:
    if not _api_key():
        return None
    stop = threading.Event()
    threading.Thread(target=run_worker, args=(session_factory, stop), name="photo-cutout", daemon=True).start()
    return stop


def list_open(*, merchant_id: int, db: Session) -> dict:
    """Ce qui attend le commerçant : photos en cours, résultats à choisir, et échecs du dernier jour."""
    rows = db.query(OnlinePhotoCutout).filter(
        OnlinePhotoCutout.merchant_id == merchant_id,
        (OnlinePhotoCutout.status.in_((*WAITING, "pending"))) | (
            OnlinePhotoCutout.status.in_(("failed", "empty")) & (OnlinePhotoCutout.created_at >= _now() - timedelta(days=1)))
    ).order_by(OnlinePhotoCutout.id).all()
    images = media_service.product_images(merchant_id=merchant_id, db=db)
    latest = {pid: last for pid, last in db.query(OnlinePhotoCutout.product_id, func.max(OnlinePhotoCutout.id)).filter(
        OnlinePhotoCutout.merchant_id == merchant_id).group_by(OnlinePhotoCutout.product_id).all()}
    items = []
    for row in rows:
        before = f"{media_service.URL_PREFIX}{row.source_key}"
        if row.status in ("failed", "empty") and (latest[row.product_id] != row.id or images.get(row.product_id) != before):
            continue  # l'échec ne concerne plus la photo actuelle
        state = ("waiting" if row.status in WAITING or (row.status == "pending" and not row.result_key)
                 else "ready" if row.status == "pending" else row.status)
        items.append({"cutout_id": row.id, "product_id": row.product_id, "state": state, "before_url": before,
                      "after_url": f"{media_service.URL_PREFIX}{row.result_key}" if row.result_key else None})
    return {"left": credits_left(merchant_id=merchant_id, db=db), "items": items}


def decide_many(*, merchant_id: int, cutout_ids: list[int], keep: bool, db: Session) -> dict:
    """Même choix pour plusieurs résultats. Un résultat périmé n'empêche pas les autres."""
    images, errors = {}, 0
    for cutout_id in dict.fromkeys(cutout_ids):
        apply_rls_context(db, merchant_id=merchant_id)
        product = db.query(OnlinePhotoCutout.product_id).filter(
            OnlinePhotoCutout.id == cutout_id, OnlinePhotoCutout.merchant_id == merchant_id).scalar()
        try:
            res = decide(merchant_id=merchant_id, cutout_id=cutout_id, keep=keep, db=db)
            if keep:
                images[str(product)] = res["image_url"]
        except ValueError:
            db.rollback()
            errors += 1
    apply_rls_context(db, merchant_id=merchant_id)
    return {"images": images, "errors": errors, "left": credits_left(merchant_id=merchant_id, db=db)}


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
            row.status = "refused"
            db.commit()
            if storage:
                storage.delete(result)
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
