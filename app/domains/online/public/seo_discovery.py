from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.models import OnlineStore
from app.domains.online.public.html_vitrine import category_slug
from app.models.category import Category
from app.models.product import Product


def list_indexable_paths(*, db: Session, only: frozenset[str] | None = None,
                         without: frozenset[str] = frozenset(), before: date | None = None) -> list[str]:
    """Adresses du plan de site ; `only` et `without` filtrent par boutique (slug), `before` par date d'ouverture."""
    stores = (
        db.query(OnlineStore)
        .filter(
            OnlineStore.is_active.is_(True),
            OnlineStore.business_type == "commerce",
        )
        .order_by(OnlineStore.id)
        .all()
    )

    paths: list[str] = []
    for store in stores:
        if store.slug in without or (only is not None and store.slug not in only):
            continue
        if before is not None and store.created_at is not None and store.created_at.date() >= before:
            continue
        paths.append(f"/shop/{store.slug}")

        publications = (
            db.query(OnlineProductPublication)
            .filter(
                OnlineProductPublication.merchant_id == store.merchant_id,
                OnlineProductPublication.is_published.is_(True),
                OnlineProductPublication.is_active.is_(True),
                OnlineProductPublication.seo_slug.is_not(None),
            )
            .order_by(
                OnlineProductPublication.display_order,
                OnlineProductPublication.id,
            )
            .all()
        )
        if only is not None:  # les pages de rayon n'existent que pour les boutiques enrichies
            names = [name for (name,) in db.query(Category.name).filter(
                Category.id.in_(select(Product.category_id).where(Product.id.in_([p.product_id for p in publications]))),
                Category.merchant_id == store.merchant_id).order_by(Category.name)]
            paths += [f"/shop/{store.slug}/rayon/{slug}" for slug in map(category_slug, names) if slug]
        for publication in publications:
            paths.append(
                f"/shop/{store.slug}/p/{publication.seo_slug}"
            )

    return paths
