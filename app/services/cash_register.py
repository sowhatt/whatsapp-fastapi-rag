"""Caisse : ouverture, mouvements d'espèces, fermeture et écart.

Le montant attendu n'est jamais saisi : il est calculé à partir des opérations
enregistrées en espèces dans la boutique pendant la session. Seul le comptage
(ouverture et fermeture) est déclaré par une personne.
"""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.cash_session import CashSession
from app.models.shop import Shop

_MOVEMENTS = {
    # Encaissements clients (ventes comptant, acomptes, remboursements de créances).
    "receipts": """
        SELECT COALESCE(SUM(p.amount), 0) FROM payments p
        JOIN shop_operations o ON o.entity_type = 'sale' AND o.entity_id = p.sale_id
        WHERE o.shop_id = :shop AND p.channel = 'cash'
          AND (p.paid_at AT TIME ZONE 'UTC') >= :since AND (p.paid_at AT TIME ZONE 'UTC') < :until""",
    "other_income": """
        SELECT COALESCE(SUM(f.amount), 0) FROM financial_entries f
        JOIN shop_operations o ON o.entity_type = 'financial_entry' AND o.entity_id = f.id
        WHERE o.shop_id = :shop AND f.channel = 'cash' AND f.entry_type = 'income'
          AND (f.created_at AT TIME ZONE 'UTC') >= :since AND (f.created_at AT TIME ZONE 'UTC') < :until""",
    "expenses": """
        SELECT COALESCE(SUM(f.amount), 0) FROM financial_entries f
        JOIN shop_operations o ON o.entity_type = 'financial_entry' AND o.entity_id = f.id
        WHERE o.shop_id = :shop AND f.channel = 'cash' AND f.entry_type = 'expense'
          AND (f.created_at AT TIME ZONE 'UTC') >= :since AND (f.created_at AT TIME ZONE 'UTC') < :until""",
    "suppliers": """
        SELECT COALESCE(SUM(sp.amount), 0) FROM supplier_payments sp
        JOIN shop_operations o ON o.entity_type = 'purchase' AND o.entity_id = sp.purchase_id
        WHERE o.shop_id = :shop AND sp.channel = 'cash'
          AND (sp.paid_at AT TIME ZONE 'UTC') >= :since AND (sp.paid_at AT TIME ZONE 'UTC') < :until""",
    "refunds": """
        SELECT COALESCE(SUM(r.amount), 0) FROM customer_refunds r
        WHERE r.shop_id = :shop AND r.channel = 'cash'
          AND r.recorded_at >= :since AND r.recorded_at < :until""",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def movements(db: Session, shop_id: int, since: datetime, until: datetime | None = None) -> dict[str, int]:
    params = {"shop": shop_id, "since": since, "until": until or _now()}
    return {key: int(db.execute(text(sql), params).scalar() or 0) for key, sql in _MOVEMENTS.items()}


def expected_cash(opening_float: int, m: dict[str, int]) -> int:
    return int(opening_float) + m["receipts"] + m["other_income"] - m["expenses"] - m["suppliers"] - m["refunds"]


def open_session_for(db: Session, shop_id: int) -> CashSession | None:
    return (
        db.query(CashSession)
        .filter(CashSession.shop_id == shop_id, CashSession.status == "open")
        .first()
    )


def shop_requires_open_cash(db: Session, shop_id: int | None) -> bool:
    if shop_id is None:
        return False
    return bool(db.query(Shop.cash_open_required).filter(Shop.id == shop_id).scalar())


def ensure_cash_open_for_sale(db: Session, shop_id: int | None) -> None:
    """Refuse une vente si la boutique exige une caisse ouverte et qu'aucune ne l'est."""
    if db.info.get("offline_sync"):
        return  # une vente faite hors ligne a déjà eu lieu : on ne la rejette pas au rejeu
    if shop_requires_open_cash(db, shop_id) and open_session_for(db, shop_id) is None:
        raise HTTPException(status_code=409, detail="La caisse est fermée. Ouvre la caisse avant de vendre.")


def open_cash(db: Session, *, merchant_id: int, shop_id: int, user_id: int | None, opening_float: int, note: str | None) -> CashSession:
    if opening_float < 0:
        raise HTTPException(status_code=422, detail="Le fond de caisse ne peut pas être négatif.")
    db.query(Shop).filter(Shop.id == shop_id).with_for_update().first()  # sérialise les ouvertures concurrentes
    if open_session_for(db, shop_id) is not None:
        raise HTTPException(status_code=409, detail="Une caisse est déjà ouverte dans cette boutique.")
    session = CashSession(
        merchant_id=merchant_id, shop_id=shop_id, status="open", opened_at=_now(),
        opened_by_user_id=user_id, opening_float=int(opening_float),
        opening_note=(note or "").strip()[:255] or None,
    )
    db.add(session)
    db.flush()
    return session


def close_cash(db: Session, *, shop_id: int, user_id: int | None, counted_cash: int, reason: str | None) -> CashSession:
    if counted_cash < 0:
        raise HTTPException(status_code=422, detail="Le montant compté ne peut pas être négatif.")
    db.query(Shop).filter(Shop.id == shop_id).with_for_update().first()
    session = open_session_for(db, shop_id)
    if session is None:
        raise HTTPException(status_code=409, detail="Aucune caisse ouverte dans cette boutique.")
    closed_at = _now()
    m = movements(db, shop_id, session.opened_at, closed_at)
    expected = expected_cash(session.opening_float, m)
    variance = int(counted_cash) - expected
    reason = (reason or "").strip()
    if variance != 0 and not reason:
        raise HTTPException(status_code=422, detail="Il y a un écart de caisse : explique-le avant de fermer.")
    session.status = "closed"
    session.closed_at = closed_at
    session.closed_by_user_id = user_id
    session.receipts_cash = m["receipts"]
    session.other_income_cash = m["other_income"]
    session.expenses_cash = m["expenses"]
    session.suppliers_cash = m["suppliers"]
    session.refunds_cash = m["refunds"]
    session.expected_cash = expected
    session.counted_cash = int(counted_cash)
    session.variance = variance
    session.variance_reason = reason[:500] or None
    session.review_status = "pending" if variance != 0 else None
    db.flush()
    return session


def review_cash(db: Session, *, session_id: int, shop_id: int, user_id: int | None, note: str | None) -> CashSession:
    session = db.query(CashSession).filter(CashSession.id == session_id, CashSession.shop_id == shop_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Session de caisse introuvable.")
    if session.status != "closed" or session.review_status != "pending":
        raise HTTPException(status_code=409, detail="Cet écart n'attend pas de validation.")
    session.review_status = "approved"
    session.reviewed_by_user_id = user_id
    session.reviewed_at = _now()
    session.review_note = (note or "").strip()[:500] or None
    db.flush()
    return session
