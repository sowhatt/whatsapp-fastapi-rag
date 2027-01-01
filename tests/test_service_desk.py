"""Métiers de service : prestation sans stock, coût calculé, agenda, devis."""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.service_desk import Appointment, Quote, ServiceSettings
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.stock_movement import StockMovement
from app.routers import service_desk as r
from app.routers.products import ProductRestockRequest, list_products, restock_product
from app.routers.public_quote import show_quote
from app.routers.sales import cancel_sale, create_sale
from app.schemas.cancel_sale import CancelSalePayload
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services.agenda_slots import free_slots, is_free
from app.services.inventory_count import create_session
from app.services.shop_context_service import set_initial_shop_stock
from app.services.trades import TRADES, clean_details


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    merchant = Merchant(whatsapp_number="22900000001", subscription_status="pilot", business_type="hairdressing",
                        shop_name="Salon <Awa>")
    session.add(merchant)
    session.flush()
    shop = Shop(merchant_id=merchant.id, name="Salon", code="s", business_timezone="Africa/Porto-Novo")
    session.add(shop)
    session.flush()
    set_current_merchant(session, merchant.id)
    session.info["pwa_shop_id"] = shop.id
    gel = Product(merchant_id=merchant.id, name="Gel", unit="pot", stock=0, price=3000, purchase_price=2000)
    session.add(gel)
    session.flush()
    set_initial_shop_stock(gel, 2, session)
    session.commit()
    session.gel = gel
    return session


def braids(db, **kw):
    values = dict(name="Tresses", price=10000, duration_minutes=180, hour_value=1000,
                  supplies=[{"product_id": db.gel.id, "uses": 10}, {"label": "Mèches", "amount": 1500}],
                  details={"audience": "Femme", "inconnu": "x"})
    return r.create_service(r.ServiceIn(**{**values, **kw}), db, None)


def appointment(**kw):
    return r.AppointmentIn(**{**dict(customer_name="Afi", starts_at=datetime(2030, 1, 7, 10), duration_minutes=60), **kw})


def test_cost_is_time_plus_supplies(db):
    service = braids(db)
    assert service.purchase_price == 3000 + 200 + 1500
    assert service.service["labour_cost"] == 3000
    assert service.service["details"] == {"audience": "Femme"}
    assert r.service_desk(db, None)["settings"]["hour_value"] == 1000
    longer = r.update_service(service.id, r.ServiceIn(name="Tresses", price=10000, duration_minutes=60, hour_value=1000), db, None)
    assert longer.purchase_price == 1000


def test_service_sells_without_stock_and_product_keeps_its_stock(db):
    service = braids(db)
    sale = create_sale(SaleCreate(items=[SaleItemCreate(product_id=service.id, quantity=3),
                                         SaleItemCreate(product_id=db.gel.id, quantity=1)], paid_amount=33000), db, None)
    line, gel_line = db.query(SaleItem).filter_by(sale_id=sale.id).order_by(SaleItem.id).all()
    assert (line.unit_cost_snapshot, line.labour_cost_snapshot, gel_line.labour_cost_snapshot) == (4700, 3000, None)
    stock = lambda pid: db.query(ShopInventory.stock).filter_by(product_id=pid).scalar()  # noqa: E731
    assert (stock(service.id), stock(db.gel.id)) == (0, 1)
    from app.services.finance_time import zone
    from app.services.service_desk import labour_value
    today = date.today()
    assert labour_value(db, db.info["pwa_shop_id"], today - timedelta(1), today + timedelta(1), zone(db, db.info["pwa_shop_id"])) == 9000
    cancel_sale(sale.id, CancelSalePayload(reason="erreur"), db, None)
    assert (stock(service.id), stock(db.gel.id)) == (0, 2)
    assert db.query(StockMovement).filter_by(product_id=service.id).count() == 0
    with pytest.raises(HTTPException):
        create_sale(SaleCreate(items=[SaleItemCreate(product_id=db.gel.id, quantity=3)], paid_amount=9000), db, None)


def test_service_is_not_counted_nor_restocked(db):
    service = braids(db)
    with pytest.raises(HTTPException) as error:
        restock_product(service.id, ProductRestockRequest(quantity=1), db, None)
    assert error.value.status_code == 400
    from app.models.inventory_count import InventoryLine
    create_session(db, kind="full")
    assert [l.product_id for l in db.query(InventoryLine)] == [db.gel.id]


def test_agenda_refuses_overlap_unless_forced(db):
    first = r.create_appointment(appointment(), db, None)
    with pytest.raises(HTTPException) as error:
        r.create_appointment(appointment(starts_at=datetime(2030, 1, 7, 10, 30)), db, None)
    assert error.value.status_code == 409
    r.create_appointment(appointment(starts_at=datetime(2030, 1, 7, 11)), db, None)
    r.create_appointment(appointment(starts_at=datetime(2030, 1, 7, 10, 30), force=True), db, None)
    r.appointment_status(first["id"], r.AppointmentStatus(status="cancelled"), db, None)
    day = r.agenda(date(2030, 1, 7), date(2030, 1, 7), db, None)
    assert [i["status"] for i in day["items"]] == ["cancelled", "confirmed", "confirmed"]


def test_free_slots_follow_hours_capacity_and_now():
    monday, hours = date(2030, 1, 7), dict(open_days="1", opens_at=540, closes_at=720)
    busy = [(datetime(2030, 1, 7, 10), 60)]
    now = datetime(2030, 1, 1)
    assert free_slots(monday, 60, busy, **hours, capacity=1, now=now) == ["09:00", "11:00"]
    assert "10:00" in free_slots(monday, 60, busy, **hours, capacity=2, now=now)
    assert free_slots(date(2030, 1, 8), 60, [], **hours, capacity=1, now=now) == []
    assert free_slots(monday, 60, [], **hours, capacity=1, now=datetime(2030, 1, 7, 10, 30)) == ["11:00"]
    # Deux rendez-vous qui se suivent n'occupent qu'une place à la fois.
    follow = [(datetime(2030, 1, 7, 9), 60), (datetime(2030, 1, 7, 10), 60)]
    assert is_free(datetime(2030, 1, 7, 9), 120, follow, 2)


def quote(db, **kw):
    values = dict(customer_name="Bio", customer_phone="+229 01 90 00 00 07", details={"style": "Chignon"},
                  items=[{"product_id": db.gel.id, "unit_price": 3000}, {"label": "Pose", "quantity": 2, "unit_price": 5000, "unit_cost": 1200}],
                  deposit_amount=4000)
    return r.create_quote(r.QuoteIn(**{**values, **kw}), db, None)


def test_quote_becomes_one_sale_with_its_costs(db):
    q = quote(db)
    assert (q["number"], q["total_amount"], q["status"]) == (1, 13000, "draft")
    out = r.quote_to_sale(q["id"], r.QuoteSale(paid_amount=4000, due_date=date.today() + timedelta(10)), db, None)
    sale = db.get(Sale, out["sale_id"])
    assert (sale.total_amount, sale.paid_amount, sale.remaining_amount) == (13000, 4000, 9000)
    assert [i.unit_cost_snapshot for i in db.query(SaleItem).order_by(SaleItem.id)] == [2000, 1200]
    assert db.query(Customer).one().debt == 9000
    assert out["quote"]["status"] == "sold"
    with pytest.raises(HTTPException) as error:
        r.quote_to_sale(q["id"], r.QuoteSale(paid_amount=13000), db, None)
    assert error.value.status_code == 409
    # La fiche technique des lignes libres n'apparaît pas au catalogue.
    assert [p.name for p in list_products(None, db, None)] == ["Gel"]
    second = quote(db, customer_name="Bio K.", customer_phone="0190000007")
    r.quote_to_sale(second["id"], r.QuoteSale(paid_amount=13000), db, None)
    assert db.query(Customer).count() == 1


def test_failed_sale_leaves_quote_open(db):
    q = quote(db, items=[{"product_id": db.gel.id, "quantity": 9, "unit_price": 3000}])
    with pytest.raises(HTTPException):
        r.quote_to_sale(q["id"], r.QuoteSale(paid_amount=27000), db, None)
    db.rollback()
    assert db.get(Quote, q["id"]).status == "draft"
    assert db.query(Sale).count() == 0


def test_public_page_hides_draft_and_costs_and_escapes(db):
    q = quote(db, customer_name="<b>Bio</b>")
    token = q["public_path"].rsplit("/", 1)[1]
    assert show_quote(token, db).status_code == 404
    r.quote_status(q["id"], r.QuoteDecision(status="sent"), db, None)
    page = show_quote(token, db).body.decode()
    assert "Salon &lt;Awa&gt;" in page and "&lt;b&gt;Bio" in page and "J’accepte" in page
    assert "1\u202f200" not in page and "Chignon" in page
    db.get(Quote, q["id"]).valid_until = date(2020, 1, 1)
    db.commit()
    assert "J’accepte" not in show_quote(token, db).body.decode()


def test_answered_quote_is_not_editable(db):
    q = quote(db)
    r.quote_status(q["id"], r.QuoteDecision(status="accepted"), db, None)
    with pytest.raises(HTTPException) as error:
        r.update_quote(q["id"], r.QuoteIn(customer_name="B", items=[{"label": "x", "unit_price": 1}]), db, None)
    assert error.value.status_code == 409


@pytest.mark.parametrize("business", ["grocery", "general_retail", None])
def test_retail_has_no_agenda_nor_quotes(db, business):
    db.query(Merchant).one().business_type = business or "beauty"
    db.commit()
    assert r.service_desk(db, None)["is_service_trade"] is False
    with pytest.raises(HTTPException) as error:
        r.service_trade(db)
    assert error.value.status_code == 403


def test_trades_are_complete():
    for trade in TRADES.values():
        assert trade["default_place"] in trade["places"] and trade["appointments"]
        for field in trade["service_fields"] + trade["quote_fields"]:
            assert field["type"] in {"text", "textarea", "select", "number", "date"}
            assert (field["type"] == "select") == bool(field.get("options"))
    with pytest.raises(ValueError):
        clean_details({"chest": "abc"}, TRADES["tailoring"]["quote_fields"])


def test_other_merchant_sees_nothing(db):
    r.create_appointment(appointment(), db, None)
    quote(db)
    db.commit()
    set_current_merchant(db, 999)
    assert db.query(Appointment).count() == 0 and db.query(Quote).count() == 0


# ---------- Suivi d'une commande de couture, alertes ----------


def order(db, **kw):
    merchant = db.query(Merchant).first()
    merchant.business_type = "tailoring"
    db.commit()
    q = quote(db, details={"garment": "Robe", "delivery_date": "2027-01-09"}, **kw)
    return r.quote_status(q["id"], r.QuoteDecision(status="accepted"), db, None)


def page_of(db, q):
    return show_quote(q["public_path"].rsplit("/", 1)[1], db).body.decode()


def test_accepted_order_is_tracked_until_delivery(db):
    assert r.quote_status(quote(db)["id"], r.QuoteDecision(status="accepted"), db, None)["stage"] is None  # coiffure
    q = order(db)
    assert (q["stage"], q["due_date"]) == ("todo", "2027-01-09")
    page = page_of(db, q)
    assert "Prévue pour le samedi 9 janvier" in page and "Votre commande est bien notée" in page
    assert [i["id"] for i in r.deliveries(db, None)["items"]] == [q["id"]]
    assert r.deliveries(db, None)["items"][0]["remaining_amount"] == 13000
    r.quote_to_sale(q["id"], r.QuoteSale(paid_amount=4000, due_date=date.today() + timedelta(10)), db, None)
    item = r.deliveries(db, None)["items"][0]
    assert (item["status"], item["stage"], item["remaining_amount"]) == ("sold", "todo", 9000)
    moved = r.quote_progress(q["id"], r.Progress(stage="ready", due_date=date(2027, 1, 12)), db, None)
    assert (moved["stage"], moved["due_date"]) == ("ready", "2027-01-12")
    assert "vous pouvez venir la chercher" in page_of(db, q) and "mardi 12 janvier" in page_of(db, q)
    with pytest.raises(HTTPException):
        r.quote_progress(q["id"], r.Progress(stage="inconnue"), db, None)
    r.quote_progress(q["id"], r.Progress(stage="delivered"), db, None)
    assert r.deliveries(db, None)["items"] == [] and "Livrée" in page_of(db, q)


def test_client_is_told_when_the_order_moves_forward(db, monkeypatch):
    from app.models.service_desk import QuoteFollower
    from app.routers import public_quote as pub
    from app.services import push

    q = order(db)
    token = q["public_path"].rsplit("/", 1)[1]
    keys = {"p256dh": "p" * 20, "auth": "a" * 10}
    good = "https://fcm.googleapis.com/fcm/send/abc"
    with pytest.raises(HTTPException):  # alertes éteintes
        pub.follow(token, pub.FollowIn(endpoint=good, keys=keys), db)
    assert "prevenir" not in page_of(db, q)
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub"); monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    assert 'id="prevenir"' in page_of(db, q)
    for bad in ("https://169.254.169.254/latest", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.pirate.net/x",
                "https://fcm.googleapis.com@pirate.net/x", "https://fcm.googleapis.com:8080/x"):
        with pytest.raises(HTTPException):
            pub.follow(token, pub.FollowIn(endpoint=bad, keys=keys), db)
    for n in range(7):
        pub.follow(token, pub.FollowIn(endpoint=good + str(n), keys=keys), db)
    pub.follow(token, pub.FollowIn(endpoint=good + "6", keys=keys), db)
    assert db.query(QuoteFollower).count() == 5
    sent = []
    monkeypatch.setattr(push, "notify_followers", lambda quote_id, payload: sent.append(payload["body"]))
    r.quote_progress(q["id"], r.Progress(stage="fitting"), db, None)
    r.quote_progress(q["id"], r.Progress(stage="doing"), db, None)  # correction : pas de message
    r.quote_progress(q["id"], r.Progress(due_date=date(2027, 1, 11)), db, None)
    assert sent == ["Votre tenue est prête pour l’essayage.", "Nouvelle date prévue : lundi 11 janvier."]


def test_online_requests_ring_once(db, monkeypatch):
    from app.services import push, request_alert

    monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub"); monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    rung = []
    monkeypatch.setattr(push, "notify_deciders", lambda _db, merchant_id, payload: rung.append((payload["title"], payload["body"], payload["tab"])))
    shop, merchant = db.query(Shop).first(), db.query(Merchant).first()
    service = braids(db)
    base = dict(merchant_id=merchant.id, shop_id=shop.id, kind="Rendez-vous", product_id=service.id, customer_name="Afi",
                starts_at=datetime(2027, 1, 9, 10), duration_minutes=60, status="requested")
    db.add_all([Appointment(**base, source="online"), Appointment(**base, source="shop"),
                Appointment(**base, source="online", created_at=datetime.utcnow() - timedelta(hours=3)),
                Quote(merchant_id=merchant.id, shop_id=shop.id, number=9, trade="hairdressing", customer_name="Bola", currency_code="XOF",
                      status="requested", source="online", public_token="t9", notes="Demande en ligne : Tresses.")])
    db.commit()
    assert request_alert.run_once(db) == 2 and request_alert.run_once(db) == 0
    assert rung == [("Nouvelle réservation", "Afi : Tresses, samedi 9 janvier à 10:00. À confirmer.", "agenda"),
                    ("Demande de devis", "Bola. Demande en ligne : Tresses.", "quotes")]


# ---------- Position de l'atelier ----------


def test_location_is_shown_only_when_the_merchant_agrees(db):
    q = order(db)
    here = dict(latitude=6.3654321987, longitude=2.4183, landmark="  Face à la <pharmacie>  ")
    saved = r.save_location(r.LocationIn(**here), db, None)["location"]
    assert (saved["latitude"], saved["is_public"], saved["landmark"]) == (6.365432, False, "Face à la <pharmacie>")
    assert "Itinéraire" not in page_of(db, q) and "pharmacie" not in page_of(db, q)
    r.save_location(r.LocationIn(**here, is_public=True), db, None)
    page = page_of(db, q)
    assert "destination=6.365432,2.418300" in page and "Face à la &lt;pharmacie&gt;" in page
    # Enregistrer une position ne crée pas d'horaires : ils seraient publiés sans avoir été réglés.
    assert db.query(ServiceSettings).count() == 0
    with pytest.raises(HTTPException):
        r.save_location(r.LocationIn(latitude=6.3), db, None)
    assert r.save_location(r.LocationIn(), db, None)["location"] is None


# ---------- Mesures gardées dans la fiche ----------


def people(db, **kw):
    return {p["person"]: {v["key"]: (v["value"], v["on"]) for v in p["values"]}
            for p in r.read_measures(**{"customer_id": None, "name": "", "phone": "", **kw}, db=db, trade="tailoring", _allowed=None)["people"]}


def test_measures_stay_on_the_customer_and_past_orders_do_not_change(db, monkeypatch):
    db.query(Merchant).first().business_type = "tailoring"
    db.commit()
    now = [datetime(2027, 1, 4, 9)]
    monkeypatch.setattr(r.desk, "shop_now", lambda *_: now[0])
    first = quote(db, customer_name="Afi", customer_phone="0196000000", details={"chest": 98, "waist": 82, "garment": "Robe"})
    now[0] = datetime(2027, 3, 1, 9)
    # Même téléphone écrit autrement ; une autre personne de la famille garde ses propres mesures.
    second = quote(db, customer_name="afi", customer_phone="+229 01 96 00 00 00", details={"chest": 98, "waist": 84})
    quote(db, customer_name="Koffi", customer_phone="0196000000", details={"chest": 110})
    assert people(db, name="AFI", phone="96000000") == {"Afi": {"chest": (98, "2027-01-04"), "waist": (84, "2027-03-01")}, "Koffi": {"chest": (110, "2027-03-01")}}
    assert list(people(db, name="Koffi", phone="0196000000"))[0] == "Koffi"
    old = db.get(Quote, first["id"])
    assert old.details["waist"] == 82
    # Rouvrir l'ancien devis sans toucher aux mesures ne ramène pas les vieux chiffres.
    r.update_quote(first["id"], r.QuoteIn(customer_name="Afi", customer_phone="0196000000", details={"chest": 98, "waist": 82},
                                          items=[{"label": "Pose", "unit_price": 5000}], deposit_amount=0), db, None)
    customer = db.query(Customer).one()
    assert people(db, customer_id=customer.id)["Afi"]["waist"][0] == 84
    r.save_measures(r.MeasuresIn(customer_id=customer.id, person="Afi", values={"waist": 86, "chest": None, "autre": 3}), db, "tailoring", None)
    assert people(db, customer_id=customer.id)["Afi"] == {"waist": (86, "2027-03-01")}
    assert db.get(Quote, second["id"]).details["waist"] == 84
    r.save_measures(r.MeasuresIn(customer_id=customer.id, person="Afi", values={"waist": None}), db, "tailoring", None)
    assert list(people(db, customer_id=customer.id)) == ["Koffi"]
    with pytest.raises(HTTPException):
        r.save_measures(r.MeasuresIn(customer_id=customer.id, person="Afi", values={"waist": 900}), db, "tailoring", None)
    assert people(db, name="Inconnue") == {}


def test_a_quote_without_measures_creates_no_customer(db):
    quote(db)
    assert db.query(Customer).count() == 0


def test_a_service_gets_no_barcode(db):
    from app.routers.products import InternalBarcodeBatch, generate_internal_barcode, generate_internal_barcodes
    service = braids(db)
    made = generate_internal_barcodes(InternalBarcodeBatch(), db, None)
    assert [row["name"] for row in made["created"]] == ["Gel"]
    with pytest.raises(HTTPException) as refused:
        generate_internal_barcode(service["id"] if isinstance(service, dict) else service.id, db, None)
    assert refused.value.status_code == 400


def test_a_service_follows_the_trade_chosen_today_and_keeps_the_old_notes(db):
    merchant = db.query(Merchant).one()
    merchant.business_type = "tailoring"
    db.commit()
    dress = r.create_service(r.ServiceIn(name="Robe", price=20000, duration_minutes=240, hour_value=0,
                                         details={"fabric": "Au choix", "lead_days": 7}), db, None)
    edit = lambda **details: r.update_service(dress.id, r.ServiceIn(  # noqa: E731
        name="Robe", price=20000, duration_minutes=60, hour_value=0, details=details), db, None).service
    merchant.business_type = "hairdressing"
    db.commit()
    service = edit(audience="Femme")
    assert service["trade"] == "hairdressing"
    assert service["details"] == {"fabric": "Au choix", "lead_days": 7, "audience": "Femme"}
    merchant.business_type = "tailoring"
    db.commit()
    assert edit(lead_days="3")["details"] == {"audience": "Femme", "lead_days": 3}
