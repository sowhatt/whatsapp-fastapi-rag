"""Whatzabi Bar B0/B1 : salle, notes de table, encaissement, clôture serveur (PWA)."""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.rbac import require_permission
from app.services import bar_service as bar

router = APIRouter(prefix="/bar", tags=["PWA bar"])


class SettingsPayload(BaseModel):
    enabled: bool


class TablePayload(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    zone: str | None = Field(default=None, max_length=50)
    position: int = Field(default=0, ge=0, le=10_000)


class OpenPayload(BaseModel):
    table_name: str = Field(min_length=1, max_length=50)
    covers: int | None = Field(default=None, ge=1, le=500)


class LinePayload(BaseModel):
    key: str = Field(min_length=8, max_length=80)
    product_id: int
    quantity: int = Field(ge=1, le=1_000)
    note: str | None = Field(default=None, max_length=120)


class LinesPayload(BaseModel):
    lines: list[LinePayload] = Field(min_length=1, max_length=50)


class VoidPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=160)


class SplitPayload(BaseModel):
    channel: str
    amount: int = Field(gt=0)
    reference: str | None = Field(default=None, max_length=100)

    @field_validator("channel", mode="before")
    @classmethod
    def _channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class PayPayload(BaseModel):
    expected_total: int = Field(ge=0)
    # Un seul moyen (ancien format) ou plusieurs.
    payment_channel: str = "cash"
    payment_reference: str | None = Field(default=None, max_length=100)
    splits: list[SplitPayload] | None = None
    # Division : seulement ces lignes ; absent = toute la note.
    line_ids: list[int] | None = None
    pay_key: str | None = Field(default=None, min_length=8, max_length=60)
    customer_id: int | None = None
    due_date: date | None = None

    @field_validator("payment_channel", mode="before")
    @classmethod
    def _channel(cls, value):
        from app.services.payment_channels import validate_channel
        return validate_channel(value)


class TransferPayload(BaseModel):
    to_table: str = Field(min_length=1, max_length=50)
    line_ids: list[int] | None = None


class ShiftClosePayload(BaseModel):
    counted_cash: int = Field(ge=0)
    reason: str | None = Field(default=None, max_length=300)


class ShiftReviewPayload(BaseModel):
    accept: bool
    note: str | None = Field(default=None, max_length=300)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _a: None = Depends(require_permission("sale.read"))):
    return {"enabled": bar.current_shop(db).tables_enabled}


@router.post("/settings")
def set_settings(payload: SettingsPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("settings.update"))):
    shop = bar.current_shop(db)
    shop.tables_enabled = payload.enabled
    db.commit()
    return {"enabled": shop.tables_enabled}


@router.get("/floor")
def floor(db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.floor(db)


@router.post("/tables")
def save_table(payload: TablePayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.manage"))):
    table = bar.save_table(db, name=payload.name, zone=payload.zone, position=payload.position)
    return {"id": table.id, "name": table.name, "zone": table.zone}


@router.delete("/tables/{table_id}", status_code=204)
def remove_table(table_id: int, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.manage"))):
    bar.remove_table(db, table_id)


@router.post("/tabs")
def open_tab(payload: OpenPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.open_tab(db, table_name=payload.table_name, covers=payload.covers))


@router.get("/tabs/{tab_id}")
def read_tab(tab_id: int, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.get_tab(db, tab_id))


@router.post("/tabs/{tab_id}/lines")
def add_lines(tab_id: int, payload: LinesPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.add_lines(db, tab_id, [line.model_dump() for line in payload.lines]))


@router.post("/tabs/{tab_id}/lines/{line_id}/void")
def void_line(tab_id: int, line_id: int, payload: VoidPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.manage"))):
    return bar.serialize(db, bar.void_line(db, tab_id, line_id, payload.reason))


@router.post("/tabs/{tab_id}/cancel")
def cancel_tab(tab_id: int, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.cancel_empty(db, tab_id))


@router.post("/tabs/{tab_id}/pay")
def pay_tab(tab_id: int, payload: PayPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    splits = [s.model_dump() for s in payload.splits] if payload.splits else None
    if splits is None:
        if payload.line_ids is None and payload.customer_id is None:
            splits = [{"channel": payload.payment_channel, "amount": payload.expected_total, "reference": payload.payment_reference}]
        else:
            splits = []
    tab, sale = bar.pay_tab(
        db, tab_id, expected_total=payload.expected_total, splits=splits, pay_key=payload.pay_key,
        line_ids=payload.line_ids, customer_id=payload.customer_id, due_date=payload.due_date,
    )
    return {"tab": bar.serialize(db, tab), "sale_id": sale.id, "sale_number": sale.sale_number}


@router.post("/tabs/{tab_id}/transfer")
def transfer_tab(tab_id: int, payload: TransferPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.transfer(db, tab_id, to_table=payload.to_table, line_ids=payload.line_ids))


@router.get("/shift")
def shift_now(user_id: int | None = None, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.shift_summary(db, user_id)


@router.post("/shift/close")
def shift_close(payload: ShiftClosePayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize_shift(db, bar.close_shift(db, counted_cash=payload.counted_cash, reason=payload.reason))


@router.get("/shifts")
def shifts(pending: bool = False, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return {"shifts": bar.list_shifts(db, only_pending=pending)}


@router.post("/shifts/{shift_id}/review")
def shift_review(shift_id: int, payload: ShiftReviewPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.manage"))):
    return bar.serialize_shift(db, bar.review_shift(db, shift_id, accept=payload.accept, note=payload.note))


class StationPayload(BaseModel):
    station: str


class PrepPayload(BaseModel):
    status: str


@router.post("/products/{product_id}/station")
def product_station(product_id: int, payload: StationPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.manage"))):
    product = bar.set_product_station(db, product_id, payload.station)
    return {"id": product.id, "station": product.station}


@router.get("/tickets")
def tickets(station: str = "bar", db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.tickets(db, station)


@router.post("/lines/{line_id}/status")
def line_status(line_id: int, payload: PrepPayload, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    item = bar.advance_line(db, line_id, payload.status)
    return {"id": item.id, "prep": item.prep_status}


@router.post("/tabs/{tab_id}/serve")
def serve_tab(tab_id: int, db: Session = Depends(get_db), _a: None = Depends(require_permission("tab.use"))):
    return bar.serialize(db, bar.serve_ready(db, tab_id))
