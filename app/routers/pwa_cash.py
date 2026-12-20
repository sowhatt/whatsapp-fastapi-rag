from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.cash_session import CashSession
from app.models.closing_notification import ClosingNotification
from app.models.merchant_user import MerchantUser
from app.models.shop import Shop
from app.rbac import current_has_permission, require_permission
from app.services import cash_register as cash
from app.services.shop_context_service import get_current_shop_id, get_current_user_id

router = APIRouter(prefix="/cash", tags=["PWA caisse"])


class OpenPayload(BaseModel):
    opening_float: int = Field(ge=0, le=1_000_000_000)
    note: str | None = Field(default=None, max_length=255)


class ClosePayload(BaseModel):
    counted_cash: int = Field(ge=0, le=1_000_000_000)
    reason: str | None = Field(default=None, max_length=500)


class ReviewPayload(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class SettingsPayload(BaseModel):
    required: bool | None = None
    closing_whatsapp: bool | None = None


def _shop(db: Session) -> int:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        raise HTTPException(status_code=409, detail="Sélectionne d'abord une boutique.")
    return shop_id


def _names(db: Session, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.query(MerchantUser).filter(MerchantUser.id.in_(ids)).all()}


def _serialize(s: CashSession, names: dict[int, str]) -> dict:
    return {
        "id": s.id, "status": s.status,
        "opened_at": s.opened_at, "opened_by": names.get(s.opened_by_user_id),
        "opening_float": s.opening_float, "opening_note": s.opening_note,
        "closed_at": s.closed_at, "closed_by": names.get(s.closed_by_user_id),
        "receipts_cash": s.receipts_cash, "other_income_cash": s.other_income_cash,
        "expenses_cash": s.expenses_cash, "suppliers_cash": s.suppliers_cash, "refunds_cash": s.refunds_cash,
        "expected_cash": s.expected_cash, "counted_cash": s.counted_cash,
        "variance": s.variance, "variance_reason": s.variance_reason,
        "review_status": s.review_status, "review_note": s.review_note,
        "reviewed_by": names.get(s.reviewed_by_user_id), "reviewed_at": s.reviewed_at,
    }


@router.get("/current")
def current_cash(db: Session = Depends(get_db), _allowed: None = Depends(require_permission("sale.read"))):
    shop_id = _shop(db)
    from app.services.closing_notifier import auto_send_enabled

    required = cash.shop_requires_open_cash(db, shop_id)
    auto = auto_send_enabled(db, shop_id)
    session = cash.open_session_for(db, shop_id)
    can_review = current_has_permission(db, "cash.review")
    if session is None:
        return {"required": required, "closing_whatsapp": auto, "session": None, "can_review": can_review}
    m = cash.movements(db, shop_id, session.opened_at)
    body = _serialize(session, _names(db, {session.opened_by_user_id}))
    body.update({
        "receipts_cash": m["receipts"], "other_income_cash": m["other_income"],
        "expenses_cash": m["expenses"], "suppliers_cash": m["suppliers"], "refunds_cash": m["refunds"],
        "expected_cash": cash.expected_cash(session.opening_float, m),
    })
    return {"required": required, "closing_whatsapp": auto, "session": body, "can_review": can_review}


@router.post("/open")
def open_cash(payload: OpenPayload, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("cash.open"))):
    shop_id = _shop(db)
    user_id = get_current_user_id(db)
    try:
        session = cash.open_cash(
            db, merchant_id=get_current_merchant(db), shop_id=shop_id, user_id=user_id,
            opening_float=payload.opening_float, note=payload.note,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Une caisse est déjà ouverte dans cette boutique.")
    return _serialize(session, _names(db, {user_id}))


@router.post("/close")
def close_cash(payload: ClosePayload, background: BackgroundTasks, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("cash.close"))):
    from app.services.closing_notifier import deliver, queue_closing_notification

    shop_id = _shop(db)
    user_id = get_current_user_id(db)
    session = cash.close_cash(db, shop_id=shop_id, user_id=user_id, counted_cash=payload.counted_cash, reason=payload.reason)
    notification_id = queue_closing_notification(db, session)
    db.commit()
    if notification_id:
        background.add_task(deliver, notification_id)  # après la réponse : la fermeture n'attend jamais Meta
    from app.services import push as push_service

    background.add_task(push_service.notify_closing, session.merchant_id, session.id, user_id)
    return _serialize(session, _names(db, {session.opened_by_user_id, user_id}))


@router.get("/history")
def cash_history(limit: int = 30, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("report.read"))):
    shop_id = _shop(db)
    rows = (
        db.query(CashSession)
        .filter(CashSession.shop_id == shop_id, CashSession.status == "closed")
        .order_by(CashSession.closed_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    names = _names(db, {i for r in rows for i in (r.opened_by_user_id, r.closed_by_user_id, r.reviewed_by_user_id)})
    return [_serialize(r, names) for r in rows]


@router.get("/{session_id}/closing")
def cash_closing(session_id: int, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("cash.close"))):
    from app.services.daily_closing import build_closing

    shop_id = _shop(db)
    session = db.query(CashSession).filter(CashSession.id == session_id, CashSession.shop_id == shop_id).first()
    if session is None or session.status != "closed":
        raise HTTPException(status_code=404, detail="Clôture introuvable.")
    data = build_closing(db, session)
    note = db.query(ClosingNotification).filter(ClosingNotification.cash_session_id == session.id).first()
    privileged = current_has_permission(db, "report.read")
    auto = bool(note) or _auto_enabled(db, shop_id)
    data.pop("template_params", None)
    data.pop("recipient", None)
    if auto and not privileged:
        # Envoi automatique actif : le vendeur ne dispose pas d'un lien modifiable.
        data["whatsapp_url"] = None
    data["notification"] = (
        {"status": note.status, "sent_at": note.sent_at, "attempts": note.attempts,
         "error": note.last_error if privileged else None} if note else None
    )
    data["auto_send"] = auto
    return data


def _auto_enabled(db: Session, shop_id: int) -> bool:
    from app.services.closing_notifier import auto_send_enabled
    return auto_send_enabled(db, shop_id)


@router.post("/{session_id}/closing/send")
def resend_closing(session_id: int, background: BackgroundTasks, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("report.read"))):
    from app.services.closing_notifier import deliver, queue_closing_notification

    shop_id = _shop(db)
    session = db.query(CashSession).filter(CashSession.id == session_id, CashSession.shop_id == shop_id).first()
    if session is None or session.status != "closed":
        raise HTTPException(status_code=404, detail="Clôture introuvable.")
    note = db.query(ClosingNotification).filter(ClosingNotification.cash_session_id == session.id).first()
    if note is None:
        if not _auto_enabled(db, shop_id):
            raise HTTPException(status_code=409, detail="L'envoi automatique n'est pas activé pour cette boutique.")
        notification_id = queue_closing_notification(db, session)
    elif note.status in ("failed", "not_configured", "skipped"):
        from app.services.daily_closing import build_closing
        closing = build_closing(db, session)
        note.recipient, note.message_text, note.status, note.last_error = closing["recipient"], closing["message"], "pending", None
        notification_id = note.id if note.recipient else None
        if not note.recipient:
            note.status, note.last_error = "skipped", "Numéro WhatsApp du propriétaire invalide."
    else:
        raise HTTPException(status_code=409, detail="Ce résumé a déjà été envoyé.")
    db.commit()
    if notification_id:
        background.add_task(deliver, notification_id)
    return {"queued": bool(notification_id)}


@router.post("/{session_id}/review")
def review_cash(session_id: int, payload: ReviewPayload, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("cash.review"))):
    shop_id = _shop(db)
    session = cash.review_cash(db, session_id=session_id, shop_id=shop_id, user_id=get_current_user_id(db), note=payload.note)
    db.commit()
    return _serialize(session, _names(db, {session.opened_by_user_id, session.closed_by_user_id, session.reviewed_by_user_id}))


@router.post("/settings")
def cash_settings(payload: SettingsPayload, db: Session = Depends(get_db), _allowed: None = Depends(require_permission("cash.review"))):
    shop_id = _shop(db)
    shop = db.query(Shop).filter(Shop.id == shop_id).first()
    if payload.required is not None:
        shop.cash_open_required = bool(payload.required)
    if payload.closing_whatsapp is not None:
        shop.closing_whatsapp_enabled = bool(payload.closing_whatsapp)
    db.commit()
    return {"required": shop.cash_open_required, "closing_whatsapp": shop.closing_whatsapp_enabled}
