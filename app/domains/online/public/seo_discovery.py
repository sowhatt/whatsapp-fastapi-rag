from __future__ import annotations

from sqlalchemy.orm import Session

from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.models import OnlineStore


def list_indexable_paths(*, db: Session, only: frozenset[str] | None = None,
                         without: frozenset[str] = frozenset()) -> list[str]:
    """Adresses du plan de site ; `only` et `without` filtrent par boutique (slug)."""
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
        for publication in publications:
            paths.append(
                f"/shop/{store.slug}/p/{publication.seo_slug}"
            )

    return paths
