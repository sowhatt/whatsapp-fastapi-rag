"""Whatzabi Bar B0 : plan de salle et notes de table.

Règles :
- une ligne ajoutée porte une clé d'idempotence : la renvoyer ne l'ajoute pas deux fois ;
- une ligne n'est jamais supprimée, elle est annulée avec auteur et motif ;
- l'encaissement crée une vente normale (stock, caisse, paiement) une seule fois ; la note est
  fermée dans la même transaction que la vente ;
- un serveur n'agit que sur ses notes ; gérant et propriétaire agissent sur toutes.
"""
import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.tenant import get_current_merchant
from app.models.merchant_user import MerchantUser
from app.models.open_tab import DiningTable, OpenTab, OpenTabItem, ServerShift, TabPayment
from app.models.product import Product
from app.models.sale import Sale
from app.models.shop import Shop
from app.rbac import current_has_permission
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services.shop_context_service import get_current_shop_id, get_current_user_id, get_effective_stock


def _refuse(detail: str, status: int = 409):
    raise HTTPException(status_code=status, detail=detail)


def current_shop(db: Session) -> Shop:
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        _refuse("Sélectionne d'abord une boutique.")
    shop = db.query(Shop).filter(Shop.id == shop_id, Shop.merchant_id == get_current_merchant(db)).first()
    if shop is None:
        _refuse("Boutique introuvable.", 404)
    return shop


def ensure_direct_sale_allowed(db: Session) -> None:
    """En mode bar, un serveur ne vend pas hors d'une note de table.

    Passent : l'encaissement d'une note (drapeau posé par `pay_tab`), le gérant et le propriétaire,
    les flux internes sans utilisateur, et la synchronisation d'une vente faite hors ligne
    (on ne peut pas savoir si elle précède l'activation du mode bar).
    """
    if db.info.get("bar_tab_sale") or db.info.get("offline_sync"):
        return
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        return
    enabled = db.query(Shop.tables_enabled).filter(Shop.id == shop_id).scalar()
    if enabled and not current_has_permission(db, "tab.manage"):
        _refuse("En mode bar, les ventes passent par une note de table. Ouvre la table, puis encaisse.", 403)


def enabled_shop(db: Session) -> Shop:
    shop = current_shop(db)
    if not shop.tables_enabled:
        _refuse("Les notes de table ne sont pas activées pour cette boutique.", 403)
    return shop


def save_table(db: Session, *, name: str, zone: str | None = None, position: int = 0) -> DiningTable:
    """Crée une table, ou réactive et met à jour celle du même nom."""
    shop = enabled_shop(db)
    name = " ".join(name.split())
    if not name:
        _refuse("Donne un nom à la table.", 422)
    table = (
        db.query(DiningTable)
        .filter(DiningTable.shop_id == shop.id, func.lower(DiningTable.name) == name.lower())
        .first()
    )
    if table is None:
        table = DiningTable(merchant_id=shop.merchant_id, shop_id=shop.id, name=name)
        db.add(table)
    table.zone = (zone or "").strip() or None
    table.position = position
    table.is_active = True
    db.commit()
    return table


def remove_table(db: Session, table_id: int) -> None:
    shop = enabled_shop(db)
    table = db.query(DiningTable).filter(DiningTable.id == table_id, DiningTable.shop_id == shop.id).first()
    if table is None:
        _refuse("Table introuvable.", 404)
    table.is_active = False
    db.commit()


def _open_tabs(db: Session, shop_id: int):
    # Les notes sans boutique viennent du bot WhatsApp antérieur à la migration 020.
    return db.query(OpenTab).filter(
        OpenTab.status == "open", (OpenTab.shop_id == shop_id) | (OpenTab.shop_id.is_(None))
    )


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.query(MerchantUser).filter(MerchantUser.id.in_(ids)).all()}


def _can_act(db: Session, tab: OpenTab) -> bool:
    if current_has_permission(db, "tab.manage"):
        return True
    return tab.server_user_id is None or tab.server_user_id == get_current_user_id(db)


def _ready_count(db: Session, tab_id: int) -> int:
    return db.query(OpenTabItem).filter(
        OpenTabItem.tab_id == tab_id, OpenTabItem.prep_status == "ready",
        OpenTabItem.voided_at.is_(None), OpenTabItem.paid_at.is_(None),
    ).count()


def serialize(db: Session, tab: OpenTab, *, with_lines: bool = True) -> dict:
    items = (
        db.query(OpenTabItem).filter(OpenTabItem.tab_id == tab.id)
        .order_by(OpenTabItem.created_at, OpenTabItem.id).all()
    ) if with_lines else []
    names = _names(db, [tab.server_user_id, *(i.voided_by_user_id for i in items)])
    body = {
        "id": tab.id, "table_name": tab.table_name, "status": tab.status, "total": tab.total_amount,
        "covers": tab.covers, "server_user_id": tab.server_user_id, "server": names.get(tab.server_user_id),
        "ready": _ready_count(db, tab.id) if not with_lines else None,
        "opened_at": tab.created_at, "closed_at": tab.closed_at, "mine": _can_act(db, tab),
    }
    if with_lines:
        body["lines"] = [
            {
                "id": i.id, "key": i.idempotency_key, "product_id": i.product_id, "name": i.product_name,
                "unit": i.unit, "quantity": i.quantity, "unit_price": i.unit_price, "total": i.line_total,
                "note": i.note, "voided": i.voided_at is not None, "void_reason": i.void_reason,
                "voided_by": names.get(i.voided_by_user_id), "paid": i.paid_at is not None,
                "station": i.station, "prep": i.prep_status,
            }
            for i in items
        ]
    return body


def floor(db: Session) -> dict:
    """Plan de salle : chaque table avec sa note ouverte, plus les notes hors plan."""
    shop = enabled_shop(db)
    tables = (
        db.query(DiningTable).filter(DiningTable.shop_id == shop.id, DiningTable.is_active.is_(True))
        .order_by(DiningTable.zone, DiningTable.position, DiningTable.name).all()
    )
    tabs = {t.table_name.lower(): t for t in _open_tabs(db, shop.id).order_by(OpenTab.id).all()}
    rows = []
    for table in tables:
        tab = tabs.pop(table.name.lower(), None)
        rows.append({
            "id": table.id, "name": table.name, "zone": table.zone,
            "tab": serialize(db, tab, with_lines=False) if tab else None,
        })
    return {"tables": rows, "other_tabs": [serialize(db, t, with_lines=False) for t in tabs.values()]}


def open_tab(db: Session, *, table_name: str, covers: int | None = None) -> OpenTab:
    """Ouvre la note d'une table, ou renvoie celle déjà ouverte (deux téléphones, même table)."""
    shop = enabled_shop(db)
    name = " ".join(table_name.split())
    if not name:
        _refuse("Indique la table.", 422)

    def existing():
        return _open_tabs(db, shop.id).filter(func.lower(OpenTab.table_name) == name.lower()).order_by(OpenTab.id).first()

    tab = existing()
    if tab is not None:
        return tab
    tab = OpenTab(
        merchant_id=shop.merchant_id, shop_id=shop.id, table_name=name, status="open",
        total_amount=0, covers=covers, server_user_id=get_current_user_id(db),
    )
    db.add(tab)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        tab = existing()
        if tab is None:
            raise
    return tab


def get_tab(db: Session, tab_id: int, *, lock: bool = False) -> OpenTab:
    shop = enabled_shop(db)
    query = db.query(OpenTab).filter(
        OpenTab.id == tab_id, (OpenTab.shop_id == shop.id) | (OpenTab.shop_id.is_(None))
    )
    if lock:
        query = query.populate_existing().with_for_update()
    tab = query.first()
    if tab is None:
        _refuse("Note introuvable.", 404)
    return tab


def _locked_tab_to_change(db: Session, tab_id: int) -> OpenTab:
    tab = get_tab(db, tab_id, lock=True)
    if not _can_act(db, tab):
        _refuse("Cette note est suivie par un autre serveur.", 403)
    return tab


def _claim(db: Session, tab: OpenTab) -> None:
    """Une note venue du bot prend la boutique et le serveur de la première action."""
    if tab.shop_id is None:
        tab.shop_id = get_current_shop_id(db)
    if tab.server_user_id is None:
        tab.server_user_id = get_current_user_id(db)


def _recompute(db: Session, tab: OpenTab) -> None:
    db.flush()
    tab.total_amount = int(
        db.query(func.coalesce(func.sum(OpenTabItem.line_total), 0))
        .filter(OpenTabItem.tab_id == tab.id, OpenTabItem.voided_at.is_(None), OpenTabItem.paid_at.is_(None))
        .scalar()
    )


def _ordered_quantity(db: Session, shop_id: int, product_id: int) -> int:
    """Quantité déjà commandée et non encaissée dans la boutique."""
    return int(
        db.query(func.coalesce(func.sum(OpenTabItem.quantity), 0))
        .join(OpenTab, OpenTab.id == OpenTabItem.tab_id)
        .filter(
            OpenTab.status == "open", OpenTab.shop_id == shop_id,
            OpenTabItem.product_id == product_id, OpenTabItem.voided_at.is_(None), OpenTabItem.paid_at.is_(None),
        )
        .scalar()
    )


def add_lines(db: Session, tab_id: int, lines: list[dict]) -> OpenTab:
    tab = _locked_tab_to_change(db, tab_id)
    known = {
        k for (k,) in db.query(OpenTabItem.idempotency_key).filter(OpenTabItem.tab_id == tab.id).all() if k
    }
    fresh = []
    for line in lines:
        if line["key"] not in known:
            known.add(line["key"])
            fresh.append(line)
    if not fresh:
        return tab  # rejeu après coupure réseau, même si la note est encaissée depuis
    if tab.status != "open":
        _refuse("Cette note est déjà fermée.")
    _claim(db, tab)
    for line in fresh:
        product = db.query(Product).filter(Product.id == line["product_id"]).first()
        if product is None:
            _refuse("Produit introuvable.", 404)
        price = int(product.price or 0)
        if price <= 0:
            _refuse(f"{product.name} n'a pas de prix de vente.")
        db.flush()
        if _ordered_quantity(db, tab.shop_id, product.id) + line["quantity"] > get_effective_stock(product, db):
            _refuse(f"Stock insuffisant pour {product.name}.")
        db.add(OpenTabItem(
            merchant_id=tab.merchant_id, tab_id=tab.id, product_id=product.id, product_name=product.name,
            unit=product.unit or "", quantity=line["quantity"], unit_price=price,
            line_total=price * line["quantity"], note=(line.get("note") or "").strip() or None,
            idempotency_key=line["key"], created_by_user_id=get_current_user_id(db),
            station=product.station or "bar", prep_status="ordered",
        ))
    _recompute(db, tab)
    db.commit()
    return tab


def void_line(db: Session, tab_id: int, line_id: int, reason: str) -> OpenTab:
    tab = _locked_tab_to_change(db, tab_id)
    reason = reason.strip()
    if not reason:
        _refuse("Indique le motif de l'annulation.", 422)
    line = db.query(OpenTabItem).filter(OpenTabItem.id == line_id, OpenTabItem.tab_id == tab.id).first()
    if line is None:
        _refuse("Ligne introuvable.", 404)
    if line.voided_at is not None:
        return tab
    if tab.status != "open":
        _refuse("Cette note est déjà fermée.")
    line.voided_at = datetime.utcnow()
    line.voided_by_user_id = get_current_user_id(db)
    line.void_reason = reason
    _recompute(db, tab)
    db.commit()
    return tab


def cancel_empty(db: Session, tab_id: int) -> OpenTab:
    """Libère une table dont la note ne contient plus aucune ligne à payer."""
    tab = _locked_tab_to_change(db, tab_id)
    if tab.status == "cancelled":
        return tab
    if tab.status != "open":
        _refuse("Cette note est déjà fermée.")
    if tab.total_amount:
        _refuse("La note contient des consommations : encaisse-la, ou fais annuler les lignes.")
    tab.status = "cancelled"
    tab.closed_at = datetime.utcnow()
    tab.closed_by_user_id = get_current_user_id(db)
    db.commit()
    return tab


def _unpaid_lines(db: Session, tab_id: int) -> list[OpenTabItem]:
    return (
        db.query(OpenTabItem)
        .filter(OpenTabItem.tab_id == tab_id, OpenTabItem.voided_at.is_(None), OpenTabItem.paid_at.is_(None))
        .order_by(OpenTabItem.id).all()
    )


def _replay(db: Session, tab: OpenTab, pay_key: str):
    done = db.query(TabPayment).filter(TabPayment.tab_id == tab.id, TabPayment.pay_key == pay_key).first()
    if done is None:
        return None
    sale = db.query(Sale).filter(Sale.offline_sale_id == done.sale_key).first()
    return (tab, sale) if sale is not None else None


def pay_tab(
    db: Session, tab_id: int, *, expected_total: int, splits: list[dict], pay_key: str | None = None,
    line_ids: list[int] | None = None, customer_id: int | None = None, due_date=None,
):
    """
    Encaisse tout ou partie de la note : la note entière, ou seulement les lignes `line_ids`
    (division par article / par parts). `splits` = [{channel, amount, reference}] : plusieurs moyens de
    paiement. Si la somme est inférieure au dû, le reste part en ardoise sur `customer_id`.
    Une même `pay_key` rejouée renvoie la même vente. Renvoie (note, vente).
    """
    from datetime import date, timedelta

    from app.models.customer import Customer
    from app.routers.sales import create_sale
    from app.schemas.sale import PaymentSplit

    pay_key = pay_key or "full"
    tab = _locked_tab_to_change(db, tab_id)
    replay = _replay(db, tab, pay_key)
    if replay is not None:
        return replay
    if tab.status == "closed" and tab.sale_key and pay_key == "full":
        sale = db.query(Sale).filter(Sale.offline_sale_id == tab.sale_key).first()
        if sale is not None:
            return tab, sale
    if tab.status != "open":
        _refuse("Cette note est déjà fermée.")
    _claim(db, tab)

    unpaid = _unpaid_lines(db, tab.id)
    if line_ids is not None:
        wanted = set(line_ids)
        chosen = [i for i in unpaid if i.id in wanted]
        if len(chosen) != len(wanted):
            _refuse("Une des lignes n'existe plus ou est déjà payée. Recharge la note.")
    else:
        chosen = unpaid
    if not chosen:
        _refuse("La note est vide, rien à encaisser.")
    due = sum(i.line_total for i in chosen)
    if expected_total != due:
        _refuse("La note a changé. Vérifie le total avant d'encaisser.")

    paid = sum(int(s["amount"]) for s in splits)
    if paid > due:
        _refuse("Le montant encaissé dépasse le total dû.", 422)
    if paid < due:
        if customer_id is None:
            _refuse("Il reste un solde : choisis le client à mettre en ardoise.", 422)
        if db.query(Customer).filter(Customer.id == customer_id).first() is None:
            _refuse("Client introuvable.", 404)
        due_date = due_date or (date.today() + timedelta(days=30))
    else:
        customer_id, due_date = None, None

    grouped: dict[tuple[int, int], int] = {}
    for item in chosen:
        key = (item.product_id, item.unit_price)
        grouped[key] = grouped.get(key, 0) + item.quantity

    sale_key = str(uuid.uuid4())  # 36 caractères : taille de sales.offline_sale_id
    now = datetime.utcnow()
    db.add(TabPayment(
        merchant_id=tab.merchant_id, shop_id=tab.shop_id, tab_id=tab.id, pay_key=pay_key,
        sale_key=sale_key, paid_by_user_id=get_current_user_id(db), total_amount=due, created_at=now,
    ))
    for item in chosen:
        item.paid_at = now
    db.flush()
    _recompute(db, tab)
    if not _unpaid_lines(db, tab.id):
        tab.status = "closed"
        tab.closed_at = now
        tab.closed_by_user_id = get_current_user_id(db)
        tab.sale_key = sale_key
    payload = SaleCreate(
        offline_sale_id=sale_key,
        items=[
            SaleItemCreate(product_id=pid, quantity=qty, unit_price=price, line_total=price * qty)
            for (pid, price), qty in grouped.items()
        ],
        paid_amount=paid,
        payment_channel=splits[0]["channel"] if splits else "cash",
        payment_splits=[PaymentSplit(**s) for s in splits] if len(splits) > 1 or (splits and splits[0].get("reference")) else None,
        customer_id=customer_id,
        due_date=due_date,
    )
    db.info["tab_prices"] = frozenset(grouped)
    db.info["bar_tab_sale"] = True
    try:
        sale = create_sale(payload, db, None)
        for item in chosen:
            item.paid_sale_id = sale.id
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.info.pop("tab_prices", None)
        db.info.pop("bar_tab_sale", None)
    return tab, sale


def transfer(db: Session, tab_id: int, *, to_table: str, line_ids: list[int] | None = None) -> OpenTab:
    """
    Déplace des lignes (ou toute la note) vers une autre table. Si la table cible a déjà une note ouverte,
    les lignes s'y ajoutent : c'est la fusion de tables. Renvoie la note de destination.
    """
    source = _locked_tab_to_change(db, tab_id)
    if source.status != "open":
        _refuse("Cette note est déjà fermée.")
    name = " ".join(to_table.split())
    if not name:
        _refuse("Indique la table de destination.", 422)
    if name.lower() == source.table_name.lower():
        _refuse("C'est déjà cette table.", 422)
    unpaid = _unpaid_lines(db, source.id)
    moved = [i for i in unpaid if line_ids is None or i.id in set(line_ids)]
    if not moved or (line_ids is not None and len(moved) != len(set(line_ids))):
        _refuse("Rien à déplacer : recharge la note.")
    target = open_tab(db, table_name=name)
    target = _locked_tab_to_change(db, target.id)
    if target.id == source.id:
        _refuse("C'est déjà cette table.", 422)
    taken = {k for (k,) in db.query(OpenTabItem.idempotency_key).filter(OpenTabItem.tab_id == target.id).all() if k}
    for item in moved:
        item.tab_id = target.id
        if item.idempotency_key in taken:
            item.idempotency_key = f"{item.idempotency_key[:40]}-m{item.id}"
    _claim(db, target)
    _recompute(db, source)
    _recompute(db, target)
    if not db.query(OpenTabItem).filter(OpenTabItem.tab_id == source.id).count():
        source.status = "cancelled"
        source.closed_at = datetime.utcnow()
        source.closed_by_user_id = get_current_user_id(db)
    db.commit()
    return target


def _shift_start(db: Session, shop_id: int, user_id: int) -> datetime | None:
    last = (
        db.query(func.max(ServerShift.closed_at))
        .filter(ServerShift.shop_id == shop_id, ServerShift.user_id == user_id).scalar()
    )
    return last


def shift_summary(db: Session, user_id: int | None = None) -> dict:
    """Ce qu'un serveur a encaissé depuis sa dernière clôture : espèces attendues, autres moyens, ardoise, annulations."""
    shop = enabled_shop(db)
    me = get_current_user_id(db)
    user_id = user_id or me
    if user_id != me and not current_has_permission(db, "tab.manage"):
        _refuse("Tu ne peux clôturer que ton propre service.", 403)
    since = _shift_start(db, shop.id, user_id)
    pays = db.query(TabPayment).filter(TabPayment.shop_id == shop.id, TabPayment.paid_by_user_id == user_id)
    if since is not None:
        pays = pays.filter(TabPayment.created_at > since)
    pays = pays.order_by(TabPayment.id).all()
    keys = [p.sale_key for p in pays]
    by_channel: dict[str, int] = {}
    credit = 0
    first = pays[0].created_at if pays else None
    if keys:
        from app.models.payment import Payment

        sales = db.query(Sale).filter(Sale.offline_sale_id.in_(keys)).all()
        credit = sum(int(s.remaining_amount or 0) for s in sales)
        for channel, amount in (
            db.query(Payment.channel, func.sum(Payment.amount))
            .filter(Payment.sale_id.in_([s.id for s in sales])).group_by(Payment.channel).all()
        ):
            by_channel[channel] = int(amount or 0)
    voids = db.query(OpenTabItem).join(OpenTab, OpenTab.id == OpenTabItem.tab_id).filter(
        OpenTab.shop_id == shop.id, OpenTabItem.voided_by_user_id == user_id, OpenTabItem.voided_at.isnot(None),
    )
    if since is not None:
        voids = voids.filter(OpenTabItem.voided_at > since)
    voids = voids.all()
    return {
        "user_id": user_id, "since": since or first, "payments": len(pays),
        "expected_cash": by_channel.get("cash", 0), "by_channel": by_channel, "credit": credit,
        "voids": {"count": len(voids), "amount": sum(v.line_total for v in voids)},
    }


def close_shift(db: Session, *, counted_cash: int, reason: str | None = None) -> ServerShift:
    import json

    shop = enabled_shop(db)
    user_id = get_current_user_id(db)
    # Verrou : deux clôtures simultanées du même serveur ne comptent pas deux fois les mêmes encaissements.
    db.query(MerchantUser).filter(MerchantUser.id == user_id).populate_existing().with_for_update().first()
    summary = shift_summary(db)
    if summary["payments"] == 0 and summary["voids"]["count"] == 0:
        _refuse("Rien à clôturer : aucun encaissement depuis ta dernière clôture.")
    variance = counted_cash - summary["expected_cash"]
    reason = (reason or "").strip() or None
    if variance != 0 and not reason:
        _refuse("Il y a un écart : indique le motif.", 422)
    shift = ServerShift(
        merchant_id=shop.merchant_id, shop_id=shop.id, user_id=user_id,
        started_at=summary["since"] or datetime.utcnow(), closed_at=datetime.utcnow(),
        expected_cash=summary["expected_cash"], counted_cash=counted_cash, variance=variance,
        variance_reason=reason,
        breakdown=json.dumps({k: summary[k] for k in ("by_channel", "credit", "voids")}),
        review_status="pending",
    )
    db.add(shift)
    db.commit()
    notify_variance(db, shift)
    return shift


def serialize_shift(db: Session, shift: ServerShift) -> dict:
    import json

    names = _names(db, [shift.user_id, shift.reviewed_by_user_id])
    return {
        "id": shift.id, "user_id": shift.user_id, "server": names.get(shift.user_id),
        "started_at": shift.started_at, "closed_at": shift.closed_at,
        "expected_cash": shift.expected_cash, "counted_cash": shift.counted_cash, "variance": shift.variance,
        "variance_reason": shift.variance_reason, "detail": json.loads(shift.breakdown or "{}"),
        "review_status": shift.review_status, "reviewed_by": names.get(shift.reviewed_by_user_id),
        "review_note": shift.review_note,
    }


def list_shifts(db: Session, *, only_pending: bool = False) -> list[dict]:
    shop = enabled_shop(db)
    q = db.query(ServerShift).filter(ServerShift.shop_id == shop.id)
    if not current_has_permission(db, "tab.manage"):
        q = q.filter(ServerShift.user_id == get_current_user_id(db))
    if only_pending:
        q = q.filter(ServerShift.review_status == "pending")
    return [serialize_shift(db, s) for s in q.order_by(ServerShift.id.desc()).limit(60).all()]


def review_shift(db: Session, shift_id: int, *, accept: bool, note: str | None = None) -> ServerShift:
    shop = enabled_shop(db)
    shift = db.query(ServerShift).filter(ServerShift.id == shift_id, ServerShift.shop_id == shop.id).populate_existing().with_for_update().first()
    if shift is None:
        _refuse("Clôture introuvable.", 404)
    if shift.review_status != "pending":
        return shift
    if not accept and not (note or "").strip():
        _refuse("Indique pourquoi tu contestes cet écart.", 422)
    shift.review_status = "accepted" if accept else "disputed"
    shift.reviewed_by_user_id = get_current_user_id(db)
    shift.reviewed_at = datetime.utcnow()
    shift.review_note = (note or "").strip() or None
    db.commit()
    return shift


# ------------------------------------------------------------------ B2 : postes de préparation
STATIONS = ("bar", "kitchen")
_NEXT = {"ordered": "preparing", "preparing": "ready", "ready": "served"}
_RANK = {"ordered": 0, "preparing": 1, "ready": 2, "served": 3}


def set_product_station(db: Session, product_id: int, station: str) -> Product:
    if station not in STATIONS:
        _refuse("Poste inconnu : bar ou cuisine.", 422)
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        _refuse("Produit introuvable.", 404)
    product.station = station
    db.commit()
    return product


def tickets(db: Session, station: str) -> dict:
    """Bons à préparer pour un poste : lignes commandées ou en préparation, regroupées par table, plus anciennes d'abord."""
    if station not in STATIONS:
        _refuse("Poste inconnu : bar ou cuisine.", 422)
    shop = enabled_shop(db)
    rows = (
        db.query(OpenTabItem, OpenTab)
        .join(OpenTab, OpenTab.id == OpenTabItem.tab_id)
        .filter(
            OpenTab.status == "open", OpenTab.shop_id == shop.id, OpenTabItem.station == station,
            OpenTabItem.prep_status.in_(("ordered", "preparing")),
            OpenTabItem.voided_at.is_(None), OpenTabItem.paid_at.is_(None),
        )
        .order_by(OpenTabItem.created_at, OpenTabItem.id).all()
    )
    names = _names(db, [t.server_user_id for _i, t in rows])
    groups: dict[int, dict] = {}
    for item, tab in rows:
        group = groups.setdefault(tab.id, {
            "tab_id": tab.id, "table_name": tab.table_name, "server": names.get(tab.server_user_id),
            "since": item.created_at, "lines": [],
        })
        group["lines"].append({
            "id": item.id, "name": item.product_name, "quantity": item.quantity, "note": item.note,
            "prep": item.prep_status, "ordered_at": item.created_at,
        })
    return {"station": station, "tickets": list(groups.values())}


def advance_line(db: Session, line_id: int, status: str) -> OpenTabItem:
    """Fait avancer une ligne : ordered → preparing → ready → served. Rejouer un statut déjà atteint ne change rien."""
    if status not in _RANK or status == "ordered":
        _refuse("Statut inconnu.", 422)
    shop = enabled_shop(db)
    item = (
        db.query(OpenTabItem).join(OpenTab, OpenTab.id == OpenTabItem.tab_id)
        .filter(OpenTabItem.id == line_id, (OpenTab.shop_id == shop.id) | (OpenTab.shop_id.is_(None)))
        .populate_existing().with_for_update(of=OpenTabItem).first()
    )
    if item is None:
        _refuse("Ligne introuvable.", 404)
    if item.voided_at is not None:
        _refuse("Cette ligne a été annulée.")
    if _RANK[item.prep_status] >= _RANK[status]:
        return item
    if status == "served" and item.prep_status != "ready":
        _refuse("Cette ligne n'est pas encore prête.")
    now = datetime.utcnow()
    if status == "preparing":
        item.prep_started_at = now
    elif status == "ready":
        item.prep_started_at = item.prep_started_at or now
        item.ready_at = now
    else:
        item.served_at = now
    item.prep_status = status
    db.commit()
    return item


def serve_ready(db: Session, tab_id: int) -> OpenTab:
    """Le serveur marque comme servies toutes les lignes prêtes de sa note."""
    tab = _locked_tab_to_change(db, tab_id)
    now = datetime.utcnow()
    for item in db.query(OpenTabItem).filter(
        OpenTabItem.tab_id == tab.id, OpenTabItem.prep_status == "ready", OpenTabItem.voided_at.is_(None)
    ).all():
        item.prep_status, item.served_at = "served", now
    db.commit()
    return tab


def notify_variance(db: Session, shift: ServerShift) -> None:
    """Prévient le patron d'un écart de caisse (notification push ; jamais bloquant)."""
    if not shift.variance:
        return
    try:
        from app.services import push

        who = _names(db, [shift.user_id]).get(shift.user_id) or "Un serveur"
        push.notify_background(shift.merchant_id, {
            "title": "Écart de caisse", "body": f"{who} : {shift.variance:+d} ({shift.variance_reason or 'sans motif'})",
            "url": "/auth/bar", "tag": f"shift-{shift.id}",
        })
    except Exception:  # noqa: BLE001
        pass
