"""Journal d'activité (PWA) — lecture seule.

Tout le personnel peut le consulter. Sans le droit `report.read` (vendeur, magasinier),
seules ses propres opérations sont visibles ; propriétaire, manager et comptable voient tout
pour la boutique sélectionnée.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.rbac import current_has_permission
from app.services import activity_feed as feed
from app.services.shop_context_service import get_current_shop_id, get_current_user_id

router = APIRouter(prefix="/activity", tags=["PWA activité"])


@router.get("/feed")
def activity_feed(
    kind: str = Query(default="all", pattern="^(all|sale|purchase|expense|cancellation|inventory)$"),
    limit: int = Query(default=30, ge=1, le=100),
    before: datetime | None = Query(default=None, description="ISO UTC : opérations plus anciennes"),
    db: Session = Depends(get_db),
):
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(status_code=409, detail="Sélectionne d'abord une boutique.")
    if before is not None and before.tzinfo is not None:
        before = before.astimezone(timezone.utc).replace(tzinfo=None)
    sees_all = current_has_permission(db, "report.read")
    user_id = get_current_user_id(db)
    only_user = None if sees_all else user_id
    if not sees_all and user_id is None:
        return {"scope": "own", "items": [], "has_more": False}
    items = feed.build_feed(
        db,
        shop_id=shop_id,
        only_user_id=only_user,
        kinds=None if kind == "all" else {kind},
        limit=limit,
        before=before,
    )
    return {
        "scope": "all" if sees_all else "own",
        "items": items,
        "has_more": len(items) == limit,
    }
