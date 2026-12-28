from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import quote

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.shared.events import NotificationEvents
from app.shared.outbox.model import OutboxEvent
from app.shared.tenancy.rls import apply_rls_bypass

from .model import OnlineNotification
from .web_push import dispatch_web_push_for_notification

# Au-delà, l'événement reste visible dans l'espace commerçant mais ne fait plus sonner le téléphone.
PUSH_MAX_AGE = timedelta(hours=1)


def whatsapp_handoff_url(*, recipient: str, message: str) -> str:
    raw = str(recipient).strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.startswith("00"):
        digits = digits[2:]
    elif not raw.startswith("+") and len(digits) == 10 and digits.startswith("01"):
        # Numéro béninois saisi sans indicatif : wa.me exige le format international.
        digits = "229" + digits
    if len(digits) < 8:
        raise ValueError("Destinataire WhatsApp invalide pour handoff.")
    return f"https://wa.me/{digits}?text={quote(str(message), safe='')}"


def _materialized_payload(row: OutboxEvent) -> dict:
    data = (row.payload or {}).get("data") or {}
    channel = str(data.get("channel") or "").strip()
    recipient_role = str(data.get("recipient_role") or "").strip()

    # Backward compatibility for J3 events already queued before the
    # PWA-first decision: merchant messages become in-app notifications,
    # customer messages become explicit WhatsApp handoffs.
    if channel == "whatsapp":
        channel = "in_app" if recipient_role == "merchant" else "whatsapp_handoff"
    message = str(data.get("message") or "").strip()
    title = str(data.get("title") or "").strip()

    if channel not in {"in_app", "whatsapp_handoff"}:
        raise ValueError(f"Canal de notification non supporté : {channel!r}")
    if not recipient_role:
        raise ValueError("recipient_role manquant.")
    if not message:
        raise ValueError("Message de notification manquant.")

    action_url = data.get("action_url")
    if channel == "whatsapp_handoff":
        recipient = data.get("recipient")
        if not recipient:
            raise ValueError("Destinataire WhatsApp manquant pour handoff.")
        action_url = whatsapp_handoff_url(
            recipient=str(recipient),
            message=message,
        )

    if not title:
        title = "Whatzabi"

    return {
        "source_event_id": row.event_id,
        "merchant_id": row.merchant_id,
        "aggregate_type": row.aggregate_type,
        "aggregate_id": row.aggregate_id,
        "recipient_role": recipient_role,
        "channel": channel,
        "title": title,
        "body": message,
        "action_url": str(action_url) if action_url else None,
        "created_at": row.created_at or datetime.utcnow(),  # heure de la commande, pas de la remise
    }


def materialize_notification_batch(
    *,
    db: Session,
    limit: int = 20,
    merchant_id: int | None = None,
    event_id: int | None = None,
    on_new_order=None,
) -> dict:
    """Persist PWA/handoff notifications, then attempt optional Push.

    `on_new_order(db=, notification=, context=)` : autre canal d'alerte, essayé après le Push.
    """
    apply_rls_bypass(db, enabled=True)
    now = datetime.utcnow()

    query = db.query(OutboxEvent).filter(
        OutboxEvent.event_type == NotificationEvents.REQUESTED,
        OutboxEvent.status == "pending",
        or_(
            OutboxEvent.next_attempt_at.is_(None),
            OutboxEvent.next_attempt_at <= now,
        ),
    )
    if merchant_id is not None:
        query = query.filter(OutboxEvent.merchant_id == merchant_id)
    if event_id is not None:
        query = query.filter(OutboxEvent.id == event_id)

    rows = (
        query.order_by(OutboxEvent.created_at, OutboxEvent.id)
        .with_for_update(skip_locked=True)
        .limit(max(1, min(limit, 100)))
        .all()
    )

    published = 0
    failed = 0

    for row in rows:
        try:
            apply_rls_bypass(db, enabled=True)
            payload = _materialized_payload(row)
            # Seule une nouvelle commande sonne : les autres étapes sont des gestes du commerçant lui-même.
            context = ((row.payload or {}).get("data") or {}).get("context") or {}
            stage = context.get("stage")
            rings = stage in (None, "created") and (row.created_at or now) >= now - PUSH_MAX_AGE
            existing = (
                db.query(OnlineNotification)
                .filter(OnlineNotification.source_event_id == row.event_id)
                .first()
            )
            if existing is None:
                db.add(OnlineNotification(**payload))
            row.status = "published"
            row.published_at = datetime.utcnow()
            row.processing_started_at = None
            row.next_attempt_at = None
            row.last_error = None
            row.provider_message_id = None
            db.commit()
            published += 1

            # This transaction starts AFTER the durable notification commit.
            # Even subscription lookup/validation/storage failures must not
            # reclassify the published event or interrupt the rest of the batch.
            try:
                apply_rls_bypass(db, enabled=True)
                persisted = (
                    db.query(OnlineNotification)
                    .filter(OnlineNotification.source_event_id == row.event_id)
                    .first()
                )
                if persisted is not None and rings:
                    try:
                        dispatch_web_push_for_notification(db=db, notification=persisted)
                    except Exception:
                        db.rollback()
                    if on_new_order is not None:
                        apply_rls_bypass(db, enabled=True)
                        on_new_order(db=db, notification=persisted, context=context)
                        db.commit()  # rend les verrous pris par ce canal
            except Exception:
                db.rollback()
        except IntegrityError:
            # A concurrent worker may have materialized the same source event.
            # The UNIQUE(source_event_id) constraint makes that a successful,
            # idempotent outcome rather than a delivery failure.
            row_id = row.id
            source_event_id = row.event_id
            db.rollback()
            apply_rls_bypass(db, enabled=True)
            existing = (
                db.query(OnlineNotification)
                .filter(OnlineNotification.source_event_id == source_event_id)
                .first()
            )
            current = db.query(OutboxEvent).filter(OutboxEvent.id == row_id).first()
            if existing is not None and current is not None:
                current.status = "published"
                current.published_at = datetime.utcnow()
                current.processing_started_at = None
                current.next_attempt_at = None
                current.last_error = None
                db.commit()
                published += 1
            else:
                if current is not None:
                    current.status = "failed"
                    current.processing_started_at = None
                    current.next_attempt_at = None
                    current.retry_count += 1
                    current.last_error = "IntegrityError: notification materialization conflict"
                    db.commit()
                failed += 1
        except ValueError as exc:
            row_id = row.id
            db.rollback()
            apply_rls_bypass(db, enabled=True)
            current = db.query(OutboxEvent).filter(OutboxEvent.id == row_id).first()
            if current is not None:
                current.status = "failed"
                current.processing_started_at = None
                current.next_attempt_at = None
                current.retry_count += 1
                current.last_error = f"{type(exc).__name__}: {exc}"[:2000]
                db.commit()
            failed += 1

    return {
        "claimed": len(rows),
        "published": published,
        "retried": 0,
        "failed": failed,
    }
