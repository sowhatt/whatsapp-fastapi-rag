"""Garde-fous sur les dates déclarées (ventes, encaissements)."""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.rbac import current_has_permission

MAX_PAST = timedelta(hours=72)
MAX_FUTURE = timedelta(minutes=5)


def check_declared_moment(db: Session, moment: datetime | None, label: str) -> None:
    """Refuse une date hors fenêtre [-72 h ; +5 min] sans permission sale.backdate."""
    if moment is None:
        return
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if moment > now + MAX_FUTURE:
        if not current_has_permission(db, "sale.backdate"):
            raise HTTPException(
                status_code=400,
                detail=f"{label} ne peut pas être dans le futur (tolérance 5 minutes)",
            )
    elif moment < now - MAX_PAST:
        if not current_has_permission(db, "sale.backdate"):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"{label} ne peut pas remonter à plus de 72 heures : "
                    "seul un propriétaire ou un gérant peut antidater "
                    "(permission sale.backdate)"
                ),
            )
